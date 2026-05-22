# textured_quad.py
# Full dashboard with:
# - RPM gauge
# - Speedometer gauge
# - Temp gauge
# - Front overlay patch image
# - Independent needle sweeps
# - Alpha blended overlay support

#pip install pyserial PyOpenGL PyOpenGL_accelerate pillow numpy

import threading
import time
import ELM327
import pygame
from OpenGL.GL import *
from OpenGL.GLUT import *
from OpenGL.GLU import *
from PIL import Image
import numpy as np

pause_for_diag = False

active_codes_dict = {}

pygame.font.init()
diag_font = pygame.font.SysFont('Consolas', 24)

# Global cache to prevent re-rendering every frame
dtc_tex_id = None
dtc_tex_size = (0, 0)
last_active_codes = ""

WINDOW_WIDTH = 1920
WINDOW_HEIGHT = 440

ASPECT = WINDOW_WIDTH / WINDOW_HEIGHT

texture_id = None
patch_texture = None
elm = None

live_rpm = 0.0
live_speed = 0.0
live_temp = 70.0

MAX_SPEED = 120

def update_diagnostic_texture(codes_dict):
    global dtc_tex_id, dtc_tex_size
    
    if not codes_dict:
        dtc_tex_id = None
        return

    MAX_LINE_WIDTH = 625  # Adjust this to fit your black space
    wrapped_lines = ["             --- ACTIVE CODES ---   "]
    wrapped_lines.append("")
    for code, desc in codes_dict.items():
        full_text = f"{code}: {desc}"
        words = full_text.split(' ')
        current_line = ""

        # Break long descriptions into multiple lines
        for word in words:
            test_line = current_line + word + " "
            # Check if adding the next word exceeds our width limit
            if diag_font.size(test_line)[0] < MAX_LINE_WIDTH:
                current_line = test_line
            else:
                wrapped_lines.append(current_line.strip())
                current_line = word + " "
        wrapped_lines.append(current_line.strip())

    # Render the wrapped text
    rendered_lines = [diag_font.render(l, True, (255, 140, 0)) for l in wrapped_lines]
    
    width = max(l.get_width() for l in rendered_lines)
    # Adding +100 height padding to ensure no vertical cutoff
    height = sum(l.get_height() for l in rendered_lines) + 100 
    
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    surf.fill((0, 0, 0, 0))
    
    y = 0
    for l in rendered_lines:
        surf.blit(l, (0, y))
        y += l.get_height() + 2 # Tiny bit of line spacing

    # Convert to texture (Update to tobytes for Raspberry Pi 5 compatibility)
    tex_data = pygame.image.tobytes(surf, "RGBA", True)
    dtc_tex_size = (width, height)

    if dtc_tex_id: glDeleteTextures(1, [dtc_tex_id])
    dtc_tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, dtc_tex_id)

    # --- ADD THESE CRITICAL LINES ---
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    
    # The fix for 32-bit transparency support
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, tex_data)

def draw_diagnostics():
    if dtc_tex_id is None:
        return

    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    
    glBindTexture(GL_TEXTURE_2D, dtc_tex_id)
    glColor4f(1.0, 1.0, 1.0, 1.0) 
    
    glPushMatrix()
    # Move X left slightly (3.4) to keep long text on screen
    # Move Y to 0.95 to start at the very top
    glTranslatef(3.6, 0.95, 0) 
    
    w, h = dtc_tex_size
    # Use a slightly larger divisor (1300.0) to shrink the text slightly if it's too wide
    glBegin(GL_QUADS)
    glTexCoord2f(0, 1); glVertex2f(0, 0)
    glTexCoord2f(1, 1); glVertex2f(w/800.0, 0)
    glTexCoord2f(1, 0); glVertex2f(w/800.0, -h/800.0)
    glTexCoord2f(0, 0); glVertex2f(0, -h/800.0)
    glEnd()
    
    glPopMatrix()
    glDisable(GL_BLEND)
    glDisable(GL_TEXTURE_2D)

# =========================================================
# LEFT GAUGE (RPM)
# =========================================================

left_pivot_x = 1.535
left_pivot_y = 0.42

left_needle_length = 0.425
left_needle_width = 0.010

left_start_angle = np.radians(212)

left_sweep_range = np.radians(-244)

# =========================================================
# RIGHT GAUGE (SPEED)
# =========================================================

right_pivot_x = 2.895
right_pivot_y = 0.40

right_needle_length = 0.465
right_needle_width = 0.010

right_start_angle = np.radians(214.5)

right_sweep_range = np.radians(-249.5)

# =========================================================
# TEMP GAUGE
# =========================================================

temp_pivot_x = 0.5
temp_pivot_y = 0.54

temp_needle_length = 0.3
temp_needle_width = 0.012

temp_start_angle = np.radians(223.5)

temp_sweep_range = np.radians(-85.5)
#temp_sweep_range = np.radians(-70)

# =========================================================
# CREATE NEEDLE
# =========================================================

def create_needle(center_x, center_y, length, width, angle):

    dx = np.cos(angle)
    dy = np.sin(angle)

    px = -dy * (width / 2)
    py =  dx * (width / 2)

    tip_x = center_x + dx * length
    tip_y = center_y + dy * length

    return np.array([

        [center_x + px, center_y + py],
        [center_x - px, center_y - py],
        [tip_x - px, tip_y - py],
        [tip_x + px, tip_y + py]

    ], dtype=np.float32)

# =========================================================
# INITIAL NEEDLES
# =========================================================

left_needle_original = create_needle(
    left_pivot_x,
    left_pivot_y,
    left_needle_length,
    left_needle_width,
    left_start_angle
)

right_needle_original = create_needle(
    right_pivot_x,
    right_pivot_y,
    right_needle_length,
    right_needle_width,
    right_start_angle
)

temp_needle_original = create_needle(
    temp_pivot_x,
    temp_pivot_y,
    temp_needle_length,
    temp_needle_width,
    temp_start_angle
)

left_needle_points = left_needle_original.copy()
right_needle_points = right_needle_original.copy()
temp_needle_points = temp_needle_original.copy()

# =========================================================
# LOAD TEXTURE
# =========================================================

def load_texture(path):

    image = Image.open(path)

    image = image.transpose(Image.FLIP_TOP_BOTTOM)

    image_data = image.convert("RGBA").tobytes()

    width, height = image.size

    tex_id = glGenTextures(1)

    glBindTexture(GL_TEXTURE_2D, tex_id)

    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)

    glTexImage2D(
        GL_TEXTURE_2D,
        0,
        GL_RGBA,
        width,
        height,
        0,
        GL_RGBA,
        GL_UNSIGNED_BYTE,
        image_data
    )

    return tex_id

# =========================================================
# INIT
# =========================================================

def init():

    global texture_id
    global patch_texture

    glClearColor(0.0, 0.0, 0.0, 1.0)

    glMatrixMode(GL_PROJECTION)

    glLoadIdentity()

    gluOrtho2D(0, ASPECT, 0, 1)

    glMatrixMode(GL_MODELVIEW)

    glEnable(GL_TEXTURE_2D)

    texture_id = load_texture("dashboard final.png")

    # Front overlay patch
    patch_texture = load_texture("patch image.png")

# =========================================================
# ROTATE NEEDLE
# =========================================================

def rotate_needle(
    original,
    output,
    pivot_x,
    pivot_y,
    theta
):

    c = np.cos(theta)
    s = np.sin(theta)

    for i, point in enumerate(original):

        tx = point[0] - pivot_x
        ty = point[1] - pivot_y

        rx = tx * c - ty * s
        ry = tx * s + ty * c

        output[i] = [
            rx + pivot_x,
            ry + pivot_y
        ]

# =========================================================
# OBD2 BACKGROUND THREAD
# =========================================================

def obd_loop():
    global live_rpm, live_speed, live_temp, pause_for_diag, last_active_codes
    global active_codes_dict # Add this global
    
    diag_counter = 200
    active_codes_dict = {}

    while True:
        try:
            if diag_counter >= 200: 
                pause_for_diag = True
                time.sleep(0.5) 
                
                current_codes = elm.PID03() 
                
                # DON'T call update_diagnostic_texture here!
                # Just store the results for the main thread to find
                code_string = str(sorted(current_codes.keys()))
                if code_string != last_active_codes:
                    active_codes_dict = current_codes 
                    last_active_codes = code_string
                
                diag_counter = 0
                pause_for_diag = False
            # ... rest of your gauge logic ...

            # --- 2. LIVE GAUGE UPDATES ---
            if not pause_for_diag:
                # Use DoPID for speed and stability
                rpm = elm.DoPID("010C")
                speed = elm.DoPID("010D")
                temp = elm.DoPID("0105")

                if rpm != "N/A": live_rpm = float(rpm)
                if speed != "N/A": live_speed = float(speed)
                if temp != "N/A": live_temp = (float(temp) * 1.8) + 32

            diag_counter += 1

        except Exception as e:
            print("OBD ERROR:", e)
            pause_for_diag = False 

        time.sleep(0.05) # Maintain 20Hz polling

# =========================================================
# UPDATE
# =========================================================

# =========================================================
# UPDATE NEEDLES FROM LIVE DATA
# =========================================================

def update():

    # =============================================
    # NORMALIZE VALUES
    # =============================================

    # --- RPM CALIBRATION DATA ---
    # data_rpm: The raw values coming from OBDSim/Terminal
    # 0 is start, then your test points at 1000, 2000, 3000, 4000
    data_rpm = [0.0, 1000.0, 2000.0, 3000.0, 3500, 4000.0, 5000, 7000.0] 

    # gauge_rpm_pos: Where the needle SHOULD point on the artwork (0.0 to 1.0 scale)
    # We adjust the input so 1000 data hits the '10' mark, 2000 hits the '20' mark, etc.
    # Calculation: (Target_Gauge_Value + Offset) / Max_Range
    gauge_rpm_pos = [
        0.0,           # 0 data points to 0
        0.14,        # 1000 data (1000/7000)
        0.278,        # 2000 data (2000/7000)
        0.425,        # 3000 data (3000/7000)
        0.5,
        0.575,        # 4000 data (4000/7000)
        0.722,
        1.0            # 7000 data points to 70 (max)
    ]

    # --- THE MATH ---
    # Use interpolation to solve the non-linear scaling
    rpm_normalized = np.interp(live_rpm, data_rpm, gauge_rpm_pos)

    # Safety clamp
    rpm_normalized = min(max(rpm_normalized, 0.0), 1.0)

    speed_normalized = min(
        max(live_speed / 120.0, 0.0),
        1.0
    )

    # --- CALIBRATION DATA ---
    # data_points: The Fahrenheit values you see in your terminal
    # 100 is the start, 192 is your 'midpoint', 235 is the top
    data_points = [100.0, 180.0, 220, 235.0] 

    # gauge_positions: Where those values should physically point on the gauge
    # 0.0 = 'C' mark, 0.59 = '180' label, 1.0 = 'H' mark
    gauge_positions = [0.0, 0.5, 0.75, 1.0]

    # --- THE MATH ---
    # This calculates the exact position based on your two segments
    temp_normalized = np.interp(live_temp, data_points, gauge_positions)

    # Safety clamp to keep the needle within the artwork boundaries
    temp_normalized = min(max(temp_normalized, 0.0), 1.0)

    # =============================================
    # CALCULATE SWEEPS
    # =============================================

    left_sweep = rpm_normalized * left_sweep_range

    right_sweep = speed_normalized * right_sweep_range

    temp_sweep = temp_normalized * temp_sweep_range

    # =============================================
    # ROTATE NEEDLES
    # =============================================

    rotate_needle(
        left_needle_original,
        left_needle_points,
        left_pivot_x,
        left_pivot_y,
        left_sweep
    )

    rotate_needle(
        right_needle_original,
        right_needle_points,
        right_pivot_x,
        right_pivot_y,
        right_sweep
    )

    rotate_needle(
        temp_needle_original,
        temp_needle_points,
        temp_pivot_x,
        temp_pivot_y,
        temp_sweep
    )

# =========================================================
# DRAW
# =========================================================

def display():
    global active_codes_dict
    
    # If the background thread found new codes, make the texture HERE
    if active_codes_dict:
        update_diagnostic_texture(active_codes_dict)
        active_codes_dict = {} # Clear it so we don't re-make the texture every frame

    glClear(GL_COLOR_BUFFER_BIT)

    glLoadIdentity()

    # =====================================================
    # DRAW DASHBOARD BACKGROUND
    # =====================================================

    glEnable(GL_TEXTURE_2D)

    glBindTexture(GL_TEXTURE_2D, texture_id)

    glColor3f(1.0, 1.0, 1.0)

    glBegin(GL_QUADS)

    glTexCoord2f(0.0, 0.0)
    glVertex2f(0, 0)

    glTexCoord2f(1.0, 0.0)
    glVertex2f(ASPECT, 0)

    glTexCoord2f(1.0, 1.0)
    glVertex2f(ASPECT, 1)

    glTexCoord2f(0.0, 1.0)
    glVertex2f(0, 1)

    glEnd()

    # =====================================================
    # DRAW NEEDLES
    # =====================================================

    glDisable(GL_TEXTURE_2D)

    glColor3f(1.0, 0.0, 0.0)

    glBegin(GL_QUADS)

    for p in left_needle_points:
        glVertex2f(p[0], p[1])

    for p in right_needle_points:
        glVertex2f(p[0], p[1])

    for p in temp_needle_points:
        glVertex2f(p[0], p[1])

    glEnd()

    # =====================================================
    # DRAW FRONT PATCH OVERLAY
    # =====================================================

    glEnable(GL_TEXTURE_2D)

    glEnable(GL_BLEND)

    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    glBindTexture(GL_TEXTURE_2D, patch_texture)

    glColor4f(1.0, 1.0, 1.0, 1.0)

    patch_w = 0.18
    patch_h = 0.6

    # Reposition after scaling
    patch_x = 0.363
    patch_y = 0.25

    glBegin(GL_QUADS)

    glTexCoord2f(0.0, 0.0)
    glVertex2f(patch_x, patch_y)

    glTexCoord2f(1.0, 0.0)
    glVertex2f(patch_x + patch_w, patch_y)

    glTexCoord2f(1.0, 1.0)
    glVertex2f(patch_x + patch_w, patch_y + patch_h)

    glTexCoord2f(0.0, 1.0)
    glVertex2f(patch_x, patch_y + patch_h)

    glEnd()

    glDisable(GL_BLEND)

    draw_diagnostics()

    glutSwapBuffers()

# =========================================================
# TIMER
# =========================================================

def timer(value):

    update()

    glutPostRedisplay()

    # 60 FPS render loop
    glutTimerFunc(16, timer, 0)





# =========================================================
# MAIN
# =========================================================

def main():

    glutInit()

    glutInitDisplayMode(GLUT_DOUBLE | GLUT_RGB)

    glutInitWindowSize(
        WINDOW_WIDTH,
        WINDOW_HEIGHT
    )

    glutCreateWindow(b"Dashboard")
    global elm

    print("Connecting to ELM327...")

    elm = ELM327.ELM327()

    result = elm.Connect()

    print("Connection Result:", result)

    print(elm.GetInitResult())

    init()

    # =====================================================
    # START OBD THREAD
    # =====================================================

    obd_thread = threading.Thread(
        target=obd_loop,
       daemon=True
    )

    obd_thread.start()

    glutDisplayFunc(display)

    glutTimerFunc(0, timer, 0)

    glutMainLoop()

if __name__ == "__main__":
    main()