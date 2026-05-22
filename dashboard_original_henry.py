# textured_quad.py
# Displays an image texture on a 2D quad using PyOpenGL + GLUT
# Rotating needle uses homogeneous coordinates correctly

from OpenGL.GL import *
from OpenGL.GLUT import *
from OpenGL.GLU import *
from PIL import Image
import numpy as np

WINDOW_WIDTH = 1920
WINDOW_HEIGHT = 440

ASPECT = WINDOW_WIDTH / WINDOW_HEIGHT

MAX_SPEED = 140

texture_id = None

speeds = [0, 10, 20, 30, 50, 70, 100]

# ==========================================
# Original needle geometry (DO NOT MODIFY)
# ==========================================

needle_length = 0.5
needle_width = 0.02

pivot_x = ASPECT / 2
pivot_y = 0.0

# 15 degrees clockwise from vertical
theta0 = np.radians(-60)

# Direction vector
dx = np.sin(theta0)
dy = np.cos(theta0)

# Perpendicular vector for width
px = -dy * (needle_width / 2)
py =  dx * (needle_width / 2)

# Tip position
tip_x = pivot_x + dx * needle_length
tip_y = pivot_y + dy * needle_length

needle_original = np.array([

    # Bottom left
    [pivot_x + px, pivot_y + py],

    # Bottom right
    [pivot_x - px, pivot_y - py],

    # Top right
    [tip_x - px, tip_y - py],

    # Top left
    [tip_x + px, tip_y + py]

], dtype=np.float32)

needle_points = needle_original.copy()


def load_texture(path):
    global texture_id

    image = Image.open(path)
    image = image.transpose(Image.FLIP_TOP_BOTTOM)

    image_data = image.convert("RGBA").tobytes()

    width, height = image.size

    texture_id = glGenTextures(1)

    glBindTexture(GL_TEXTURE_2D, texture_id)

    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT)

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

    glBindTexture(GL_TEXTURE_2D, 0)


def init():

    glClearColor(0.1, 0.1, 0.1, 1.0)

    # ==========================================
    # Projection with aspect correction
    # ==========================================

    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()

    gluOrtho2D(0, ASPECT, 0, 1)

    glMatrixMode(GL_MODELVIEW)

    glEnable(GL_TEXTURE_2D)

    load_texture("dashboard final.png")


def display():

    glClear(GL_COLOR_BUFFER_BIT)

    glLoadIdentity()

    # ==========================================
    # Draw textured background
    # ==========================================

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

    # ==========================================
    # Draw rotating needle
    # ==========================================

    glDisable(GL_TEXTURE_2D)

    glColor3f(1.0, 0.0, 0.0)

    glBegin(GL_QUADS)

    for point in needle_points:
        glVertex2f(point[0], point[1])

    glEnd()

    glutSwapBuffers()


def update(timestep):

    global needle_points

    # ==========================================
    # Needle angle
    # ==========================================

    theta = -(speeds[timestep] / MAX_SPEED) * np.pi

    pivot_x = ASPECT / 2
    pivot_y = 0.0

    # ==========================================
    # Homogeneous transforms
    # ==========================================

    # Translate pivot to origin
    T1 = np.array([
        [1, 0, -pivot_x],
        [0, 1, -pivot_y],
        [0, 0, 1]
    ], dtype=np.float32)

    # Rotation matrix
    R = np.array([
        [np.cos(theta), -np.sin(theta), 0],
        [np.sin(theta),  np.cos(theta), 0],
        [0, 0, 1]
    ], dtype=np.float32)

    # Translate back
    T2 = np.array([
        [1, 0, pivot_x],
        [0, 1, pivot_y],
        [0, 0, 1]
    ], dtype=np.float32)

    # Final transform
    transform = T2 @ R @ T1

    # ==========================================
    # Apply transform to ORIGINAL geometry
    # ==========================================

    for i, point in enumerate(needle_original):

        homogeneous_point = np.array([
            point[0],
            point[1],
            1
        ], dtype=np.float32)

        transformed = transform @ homogeneous_point

        needle_points[i] = transformed[:2]


current_timestep = 0


def timer(value):

    global current_timestep

    update(current_timestep)

    current_timestep += 1

    if current_timestep >= len(speeds):
        current_timestep = 0

    glutPostRedisplay()

    glutTimerFunc(1000, timer, 0)


def main():

    glutInit()

    glutInitDisplayMode(GLUT_DOUBLE | GLUT_RGB)

    glutInitWindowSize(WINDOW_WIDTH, WINDOW_HEIGHT)

    glutCreateWindow(b"Textured Quad")

    init()

    glutDisplayFunc(display)

    glutTimerFunc(0, timer, 0)

    glutMainLoop()


if __name__ == "__main__":
    main()