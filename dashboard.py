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
warning_font = pygame.font.SysFont('Impact', 32)
volt_font = pygame.font.SysFont('Consolas', 48, bold=True)

live_volt = 12.0 # Default starting voltage
volt_tex_id = None
last_volt_val = ""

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
    global live_volt, live_rpm, live_speed, live_temp, pause_for_diag, last_active_codes
    global active_codes_dict 
    
    diag_counter = 200
    active_codes_dict = {}

    while True:
        try:
            # --- 1. DIAGNOSTIC UPDATES (Every 200 cycles) ---
            if diag_counter >= 200: 
                pause_for_diag = True
                time.sleep(0.2) # Short settle time before mode 03
                
                # Fetch stored trouble codes
                current_codes = elm.PID03() 
                
                # Update global dict only if codes changed to save UI cycles
                code_string = str(sorted(current_codes.keys()))
                if code_string != last_active_codes:
                    active_codes_dict = current_codes 
                    last_active_codes = code_string
                
                diag_counter = 0
                pause_for_diag = False

            # --- 2. LIVE GAUGE UPDATES ---
            if not pause_for_diag:
                # --- RPM ---
                # Flush buffer to fix the "Off-by-One" / Gauge Swapping issue
                elm.ELM327.reset_input_buffer() 
                rpm = elm.DoPID("010C")
                if isinstance(rpm, (int, float)):
                    live_rpm = float(rpm)
                time.sleep(0.02) # Give ELM time to process next command

                # --- SPEED ---
                elm.ELM327.reset_input_buffer()
                speed = elm.DoPID("010D")
                if isinstance(speed, (int, float)):
                    live_speed = float(speed)
                time.sleep(0.02)

                # --- TEMP ---
                elm.ELM327.reset_input_buffer()
                temp = elm.DoPID("0105")
                if isinstance(temp, (int, float)):
                    # Convert C to F for the gauge artwork
                    live_temp = (float(temp) * 1.8) + 32
                time.sleep(0.02)

                # --- VOLTAGE ---
                elm.ELM327.reset_input_buffer()
                v_str = elm.GetVoltage()
                if v_str:
                    # Sanitize voltage string to prevent non-hex errors
                    clean_v = "".join(c for c in v_str if c.isdigit() or c == '.')
                    if clean_v:
                        try:
                            live_volt = float(clean_v)
                        except ValueError:
                            pass

            diag_counter += 1

        except Exception as e:
            print(f"OBD LOOP ERROR: {e}")
            pause_for_diag = False # Ensure we never get stuck in diagnostic pause

        # Polling rate: roughly 20Hz for smooth needle movement
        time.sleep(0.05)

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

def update_volt_texture(value):
    global volt_tex_id
    # Format to one decimal place
    text = f"{value:.1f}"
    
    # Render in Orange (255, 140, 0)
    surf = volt_font.render(text, True, (255, 140, 0))
    w, h = surf.get_size()
    tex_data = pygame.image.tobytes(surf, "RGBA", True)
    
    if volt_tex_id is None:
        volt_tex_id = glGenTextures(1)
    
    glBindTexture(GL_TEXTURE_2D, volt_tex_id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, tex_data)
    return (w, h)

# Global to store the size for drawing
volt_tex_size = (0, 0)

def draw_patch():
    # Only draw if the patch image loaded correctly
    if patch_texture is not None:
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glBindTexture(GL_TEXTURE_2D, patch_texture)
        glColor4f(1.0, 1.0, 1.0, 1.0)
        
        glBegin(GL_QUADS)
        glTexCoord2f(0, 0); glVertex2f(0, 0)
        glTexCoord2f(1, 0); glVertex2f(ASPECT, 0)
        glTexCoord2f(1, 1); glVertex2f(ASPECT, 1)
        glTexCoord2f(0, 1); glVertex2f(0, 1)
        glEnd()
        
        glDisable(GL_BLEND)

def display():
    global last_volt_val, volt_tex_size, active_codes_dict

    glClear(GL_COLOR_BUFFER_BIT)
    glLoadIdentity()

    # 1. Draw Background
    glEnable(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, texture_id)
    glColor3f(1.0, 1.0, 1.0)
    glBegin(GL_QUADS)
    glTexCoord2f(0.0, 0.0); glVertex2f(0, 0)
    glTexCoord2f(1.0, 0.0); glVertex2f(ASPECT, 0)
    glTexCoord2f(1.0, 1.0); glVertex2f(ASPECT, 1)
    glTexCoord2f(0.0, 1.0); glVertex2f(0, 1)
    glEnd()
    
    # --- ADD THIS LINE HERE TO FIX THE WHITE GHOSTING ---
    glDisable(GL_TEXTURE_2D) 

    # 2. Draw Needles (Now they will be solid red, not white)
    glColor3f(1.0, 0.0, 0.0)
    glBegin(GL_QUADS)
    for p in left_needle_points: glVertex2f(p[0], p[1])
    for p in right_needle_points: glVertex2f(p[0], p[1])
    for p in temp_needle_points: glVertex2f(p[0], p[1])
    glEnd()

    # 3. Draw Overlays
    #draw_patch() 
    if volt_tex_id:
        draw_voltage()
    draw_diagnostics()

    glutSwapBuffers()

# Cache the warning texture to avoid re-generating it every frame
overheat_tex_id = None

def draw_voltage():
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glBindTexture(GL_TEXTURE_2D, volt_tex_id)
    glColor4f(1.0, 1.0, 1.0, 1.0)
    
    glPushMatrix()
    # Try 0.95 to move it horizontally toward the VOLT label area
    glTranslatef(0.95, 0.22, 0)
    
    w, h = volt_tex_size
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(w/1000.0, 0)
    glTexCoord2f(1, 1); glVertex2f(w/1000.0, h/1000.0)
    glTexCoord2f(0, 1); glVertex2f(0, h/1000.0)
    glEnd()
    glPopMatrix()
    glDisable(GL_BLEND)

def draw_overheat_warning():
    global overheat_tex_id
    
    # 1. Create the texture if it doesn't exist yet
    if overheat_tex_id is None:
        # Render a Bright Red 'H'
        surf = warning_font.render("H", True, (255, 0, 0))
        w, h = surf.get_size()
        tex_data = pygame.image.tobytes(surf, "RGBA", True)
        
        overheat_tex_id = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, overheat_tex_id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, tex_data)

    # 2. Draw the 'H' over the existing gauge artwork
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glBindTexture(GL_TEXTURE_2D, overheat_tex_id)
    glColor4f(1.0, 1.0, 1.0, 1.0)
    
    glPushMatrix()
    # Coordinates to align with the 'H' on your specific Temp Gauge
    # Adjust these X/Y values slightly to perfectly 'paint' over the original
    glTranslatef(0.192, 0.715, 0) 
    
    # Scale the H to match the artwork size
    glBegin(GL_QUADS)
    # Standard mapping for Pygame-to-OpenGL textures
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(0.05, 0)
    glTexCoord2f(1, 1); glVertex2f(0.05, 0.111)
    glTexCoord2f(0, 1); glVertex2f(0, 0.111)
    glEnd()
    
    glPopMatrix()
    glDisable(GL_BLEND)

# =========================================================
# TIMER
# =========================================================

def timer(value):

    update()

    glutPostRedisplay()

    # 60 FPS render loop
    glutTimerFunc(16, timer, 0)





def idle():

    global last_volt_val
    global volt_tex_size

    # Update needle positions
    update()

    # Only rebuild voltage texture if changed
    current_volt_str = f"{live_volt:.1f}"

    if current_volt_str != last_volt_val:

        volt_tex_size = update_volt_texture(live_volt)

        last_volt_val = current_volt_str

    # Update diagnostics texture
    update_diagnostic_texture(active_codes_dict)

    # Force redraw
    glutPostRedisplay()


# =========================================================
# MAIN
# =========================================================

def main():

    global elm

    # =============================================
    # INIT GLUT
    # =============================================

    glutInit()

    glutInitDisplayMode(GLUT_DOUBLE | GLUT_RGBA)

    glutInitWindowSize(
        WINDOW_WIDTH,
        WINDOW_HEIGHT
    )

    glutCreateWindow(b"OBDII Dashboard")

    # =============================================
    # INIT OPENGL
    # =============================================

    init()

    # =============================================
    # REGISTER CALLBACKS
    # =============================================

    glutDisplayFunc(display)

    glutIdleFunc(idle)

    # =============================================
    # CONNECT TO ELM327
    # =============================================

    print("Connecting to ELM327...")

    elm = ELM327.ELM327()

    result = elm.Connect()

    if result == ELM327.CONNECT_SUCCESS:

        print("ELM327 CONNECTED")

        # Start OBD polling thread
        obd_thread = threading.Thread(
            target=obd_loop,
            daemon=True
        )

        obd_thread.start()

    else:

        print("FAILED TO CONNECT TO ELM327")
        print(elm.GetInitResult())

    # =============================================
    # START MAIN LOOP
    # =============================================

    glutMainLoop()

if __name__ == "__main__":
    main()