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

#conditional for if running on a raspberry pi
try:
    import RPi.GPIO as GPIO
    IS_RPI = True
except (ImportError, RuntimeError):
    IS_RPI = False
    print("GPIO not found. Running in PC Simulation Mode.")

# Pin Definitions
HOT_LIGHT_PIN = 17 
OIL_LIGHT_PIN = 27

if IS_RPI:
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(HOT_LIGHT_PIN, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(OIL_LIGHT_PIN, GPIO.OUT, initial=GPIO.LOW)

last_active_codes = "INIT_FORCE_UPDATE" # Force the first comparison to fail
active_codes_dict = {}

pause_for_diag = False

pygame.font.init()
diag_font = pygame.font.SysFont('Consolas', 24)
warning_font = pygame.font.SysFont('Impact', 32)
volt_font = pygame.font.SysFont('Consolas', 48, bold=True)

live_volt = 12.0 # Default starting voltage
volt_tex_id = None
last_volt_val = ""
last_volt_update = 0

# Global cache to prevent re-rendering every frame
dtc_tex_id = None
dtc_tex_size = (0, 0)

live_oil = 0.0
oil_tex_id = None
oil_tex_size = (0, 0)
last_oil_val = ""

WINDOW_WIDTH = 1920
WINDOW_HEIGHT = 440

ASPECT = WINDOW_WIDTH / WINDOW_HEIGHT

texture_id = None
patch_texture = None
elm = None

live_rpm = 0.0
live_speed = 0.0
live_temp = 70.0

left_sweep = 0.0
right_sweep = 0.0
temp_sweep = 0.0

# Smoothing Globals
last_update_time = time.time()

# These store where the needle is ACTUALLY pointing right now
current_rpm_ptr = 0.0
current_speed_ptr = 0.0
current_temp_ptr = 0.0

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

def update_oil_texture(value):
    global oil_tex_id
    # Format as whole number PSI
    text = f"{int(value)}"
    
    # Render in Orange (255, 140, 0)
    surf = volt_font.render(text, True, (255, 140, 0))
    w, h = surf.get_size()
    tex_data = pygame.image.tobytes(surf, "RGBA", True)
    
    if oil_tex_id is None:
        oil_tex_id = glGenTextures(1)
    
    glBindTexture(GL_TEXTURE_2D, oil_tex_id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, tex_data)
    return (w, h)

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

needle_tex_id = None

def init():

    glutSetCursor(GLUT_CURSOR_NONE) # Hides the cursor within the window
    
    global texture_id
    global patch_texture
    global needle_tex_id

    glClearColor(0.0, 0.0, 0.0, 1.0)

    glMatrixMode(GL_PROJECTION)

    glLoadIdentity()

    gluOrtho2D(0, ASPECT, 0, 1)

    glMatrixMode(GL_MODELVIEW)

    glEnable(GL_TEXTURE_2D)

    texture_id = load_texture("dashboard final.png")

    # Front overlay patch
    patch_texture = load_texture("patch image.png")

    needle_tex_id = load_texture("Needle Final.png")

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
    global active_codes_dict, live_oil, last_volt_update

    VOLT_INTERVAL = 7
    diag_counter = 0 # Start at 0
    loop_count = 0 

    while True:
        current_time = time.time()
        try:
            # --- 1. DIAGNOSTIC UPDATES (Check codes every 50 loops) ---
            if diag_counter >= 50: 
                pause_for_diag = True
                # Use the existing PID03 in ELM327.py
                current_codes = elm.PID03() 
                
                # Check if we actually got something back
                if current_codes is not None:
                    active_codes_dict = current_codes 
                
                diag_counter = 0
                pause_for_diag = False

            # --- 2. LIVE GAUGE UPDATES ---
            if not pause_for_diag:
                # RPM & SPEED (High Priority)
                rpm = elm.DoPID("010C")
                if isinstance(rpm, (int, float)): live_rpm = float(rpm)

                speed = elm.DoPID("010D")
                if isinstance(speed, (int, float)): live_speed = float(speed)

                # TEMP (Medium Priority - Every 4 Loops)
                if loop_count % 4 == 0:
                    temp = elm.DoPID("0105")
                    if isinstance(temp, (int, float)): live_temp = (float(temp) * 1.8) + 32

                # OIL (Low Priority - every 15 cycles)
                if loop_count % 15 == 0:
                    
                    oil_raw = elm.DoPID("22115C") 
                    if isinstance(oil_raw, (int, float)): live_oil = float(oil_raw) * 0.65 

                # VOLTAGE
                if current_time - last_volt_update >= VOLT_INTERVAL:
                    v_str = elm.GetVoltage()
                    if v_str:
                        clean_v = "".join(c for c in v_str if c.isdigit() or c == '.')
                        try:
                            live_volt = float(clean_v)
                            last_volt_update = current_time 
                        except ValueError: pass

            diag_counter += 1
            loop_count = (loop_count + 1) % 1000

        except Exception as e:
            print(f"OBD LOOP ERROR: {e}")
            pause_for_diag = False 

        time.sleep(0.005) #

# =========================================================
# UPDATE
# =========================================================

# =========================================================
# UPDATE NEEDLES FROM LIVE DATA
# =========================================================

def update():
    global current_rpm_ptr, current_speed_ptr, current_temp_ptr, last_update_time
    global left_sweep, right_sweep, temp_sweep

    # Calculate Delta-Time (seconds passed since last frame)
    now = time.time()
    dt = now - last_update_time
    last_update_time = now

    # 1. CALCULATE TARGETS (Your existing calibration math)
    data_rpm = [0.0, 1000.0, 2000.0, 3000.0, 3500, 4000.0, 5000, 7000.0]
    gauge_rpm_pos = [0.0, 0.14, 0.278, 0.425, 0.5, 0.575, 0.722, 1.0]
    target_rpm = np.interp(live_rpm, data_rpm, gauge_rpm_pos)
    
    target_speed = min(max(live_speed / 120.0, 0.0), 1.0)
    
    data_temp = [100.0, 180.0, 220, 235.0]
    gauge_temp_pos = [0.0, 0.5, 0.75, 1.0]
    target_temp = np.interp(live_temp, data_temp, gauge_temp_pos)

    # 2. TIME-BASED SMOOTHING ENGINE
    # LERP_SPEED: 5.0 is smooth/heavy, 10.0 is snappy/light.
    # Because we use 'dt', this will look the same on PC and Raspberry Pi.
    lerp_speed = 7.0
    factor = 1.0 - np.exp(-lerp_speed * dt)

    current_rpm_ptr += (target_rpm - current_rpm_ptr) * factor
    current_speed_ptr += (target_speed - current_speed_ptr) * factor
    current_temp_ptr += (target_temp - current_temp_ptr) * factor

    # 3. CONVERT TO SWEEPS
    left_sweep = current_rpm_ptr * left_sweep_range
    right_sweep = current_speed_ptr * right_sweep_range
    temp_sweep = current_temp_ptr * temp_sweep_range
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
        
        # Settings from old patch implementation
        patch_w = 0.18
        patch_h = 0.6
        patch_x = 0.363
        patch_y = 0.25
        
        glBegin(GL_QUADS)
        glTexCoord2f(0.0, 0.0); glVertex2f(patch_x, patch_y)
        glTexCoord2f(1.0, 0.0); glVertex2f(patch_x + patch_w, patch_y)
        glTexCoord2f(1.0, 1.0); glVertex2f(patch_x + patch_w, patch_y + patch_h)
        glTexCoord2f(0.0, 1.0); glVertex2f(patch_x, patch_y + patch_h)
        glEnd()
        
        glDisable(GL_BLEND)

def draw_textured_needle(tex_id, px, py, length, width, start_angle, sweep):
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    glColor4f(1.0, 1.0, 1.0, 1.0) # Ensure needle isn't tinted

    glPushMatrix()
    # 1. Move to the pivot point on the dashboard
    glTranslatef(px, py, 0) 
    # 2. Rotate (Convert radians to degrees for OpenGL)
    rotation_deg = np.degrees(start_angle + sweep)
    glRotatef(rotation_deg, 0, 0, 1)
    
    # Adjust 'x_offset' to pull the needle back over the pivot.
    # If the needle is too far "out", use a negative number like -0.05
    x_offset = -0.125 # Tune this value until the rotation is tight
    hw = width / 2
    
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(x_offset, -hw)
    glTexCoord2f(1, 0); glVertex2f(length + x_offset, -hw)
    glTexCoord2f(1, 1); glVertex2f(length + x_offset, hw)
    glTexCoord2f(0, 1); glVertex2f(x_offset, hw)
    glEnd()
    
    glPopMatrix()
    glDisable(GL_BLEND)

def display():
    global last_volt_val, volt_tex_size, active_codes_dict
    global left_sweep, right_sweep, temp_sweep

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

    # 2. Draw Textured Needles
    # --- RPM NEEDLE ---
    draw_textured_needle(needle_tex_id, left_pivot_x, left_pivot_y, 
                        0.67,  # LENGTH (Was 0.425) - Increase this for a longer needle
                        0.5,   # WIDTH (Was 0.04) - Increase this for a thicker needle
                        left_start_angle, left_sweep)

    # --- SPEED NEEDLE ---
    draw_textured_needle(needle_tex_id, right_pivot_x, right_pivot_y, 
                        0.72,  # LENGTH (Was 0.465)
                        0.5,   # WIDTH (Was 0.04)
                        right_start_angle, right_sweep)

    # --- TEMP NEEDLE ---
    draw_textured_needle(needle_tex_id, temp_pivot_x, temp_pivot_y, 
                        0.52,   # LENGTH (Was 0.3)
                        0.5,   # WIDTH (Was 0.03)
                        temp_start_angle, temp_sweep)

    # 3. Draw Overlays (Re-enable textures for everything else)
    glEnable(GL_TEXTURE_2D) 
    
    # Uncommented the patch call to make it appear
    draw_patch() 
    
    if volt_tex_id:
        draw_voltage()
    
    if oil_tex_id:
        draw_oil()

    draw_diagnostics()
    
    # Ensure the overheat warning is called if temp is high
    if live_temp > 238:
        draw_overheat_warning()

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
    glTranslatef(0.605, 0.28, 0)
    
    w, h = volt_tex_size
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(w/600.0, 0)
    glTexCoord2f(1, 1); glVertex2f(w/600.0, h/600.0)
    glTexCoord2f(0, 1); glVertex2f(0, h/600.0)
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

def draw_oil():
    if oil_tex_id is None: return
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glBindTexture(GL_TEXTURE_2D, oil_tex_id)
    
    glPushMatrix()
    # X: 1.15 (Aligned with your new Voltage position)
    # Y: 0.45 (Shifted up to align with the OIL label)
    glTranslatef(0.65, 0.665, 0) 
    
    w, h = oil_tex_size
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(w/600.0, 0)
    glTexCoord2f(1, 1); glVertex2f(w/600.0, h/600.0)
    glTexCoord2f(0, 1); glVertex2f(0, h/600.0)
    glEnd()
    glPopMatrix()

# =========================================================
# TIMER
# =========================================================

def timer(value):

    update()

    glutPostRedisplay()

    # 60 FPS render loop
    glutTimerFunc(16, timer, 0)





def idle():
    global last_volt_val, volt_tex_size
    global last_oil_val, oil_tex_size
    global last_active_codes
    global live_oil, live_volt, active_codes_dict

    # 1. Update needle positions (This MUST run every frame for smooth lerp)
    update()

    # 2. Only rebuild voltage texture if value changed
    current_volt_str = f"{live_volt:.1f}"
    if current_volt_str != last_volt_val:
        volt_tex_size = update_volt_texture(live_volt)
        last_volt_val = current_volt_str

    # 3. Only rebuild oil texture if value changed
    current_oil_str = str(int(live_oil)) 
    if current_oil_str != last_oil_val:
        oil_tex_size = update_oil_texture(live_oil)
        last_oil_val = current_oil_str

    # DIAGNOSTICS FIX:
    # Convert the current keys to a string to detect a change in codes
    current_codes_str = str(sorted(active_codes_dict.keys()))
    
    # If it's the very first run, force the update
    if current_codes_str != last_active_codes or last_active_codes == "INIT_FORCE_UPDATE":
        update_diagnostic_texture(active_codes_dict)
        last_active_codes = current_codes_str
        #print(f"Diagnostics Updated: {active_codes_dict}") # Debug to console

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
    
    # Use the Pi 5's native resolution
    glutInitWindowSize(WINDOW_WIDTH, WINDOW_HEIGHT) 
    glutCreateWindow(b"OBDII Dashboard")
    
    # --- ADD THIS LINE ---
    glutFullScreen() # Tells GLUT to remove borders and cover the taskbar
    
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
    try:
        main()
    except Exception as e:
        print(f"Dashboard crashed with error: {e}")
    finally:
        # Check if we are on the Pi before trying to clean up
        if 'IS_RPI' in globals() and IS_RPI:
            print("Cleaning up GPIO pins...")
            GPIO.cleanup() #
        else:
            print("Closing dashboard on PC.")