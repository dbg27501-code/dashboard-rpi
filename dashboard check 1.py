# textured_quad.py
# Full dashboard with:
# - RPM gauge
# - Speedometer gauge
# - Temp gauge
# - Front overlay patch image
# - Independent needle sweeps
# - Alpha blended overlay support

from OpenGL.GL import *
from OpenGL.GLUT import *
from OpenGL.GLU import *
from PIL import Image
import numpy as np

WINDOW_WIDTH = 1920
WINDOW_HEIGHT = 440

ASPECT = WINDOW_WIDTH / WINDOW_HEIGHT

texture_id = None
patch_texture = None

MAX_SPEED = 120

speeds = [0, 10, 20, 30, 50, 70, 100, 120]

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
# UPDATE
# =========================================================

def update(timestep):

    normalized = speeds[timestep] / MAX_SPEED

    left_sweep = normalized * left_sweep_range

    right_sweep = normalized * right_sweep_range

    temp_sweep = normalized * temp_sweep_range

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

    glutSwapBuffers()

# =========================================================
# TIMER
# =========================================================

current_timestep = 0

def timer(value):

    global current_timestep

    update(current_timestep)

    current_timestep += 1

    if current_timestep >= len(speeds):
        current_timestep = 0

    glutPostRedisplay()

    glutTimerFunc(1000, timer, 0)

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

    init()

    glutDisplayFunc(display)

    glutTimerFunc(0, timer, 0)

    glutMainLoop()

if __name__ == "__main__":
    main()