
import pygame
import serial
import time

# ESP32-S3 connection
PORT = "COM10"
BAUD = 115200

ser = serial.Serial(PORT, BAUD, timeout=0.1)

# Allow ESP32 to reset
time.sleep(2)

pygame.init()

screen = pygame.display.set_mode((500, 350))
pygame.display.set_caption("ESP32 Robot Controller")

clock = pygame.time.Clock()

font = pygame.font.SysFont(None, 36)
small_font = pygame.font.SysFont(None, 24)

running = True
last_command = None


def get_command(keys):

    # Emergency stop
    if keys[pygame.K_SPACE]:
        return 'x'

    # Rotation
    j = keys[pygame.K_j]
    l = keys[pygame.K_l]

    if j and not l:
        return 'j'

    if l and not j:
        return 'l'

    # Movement
    w = keys[pygame.K_w]
    s = keys[pygame.K_s]
    a = keys[pygame.K_a]
    d = keys[pygame.K_d]

    # Forward
    if w and not s:
        if a and not d:
            return 'q'
        if d and not a:
            return 'e'
        return 'w'

    # Backward
    if s and not w:
        if a and not d:
            return 'z'
        if d and not a:
            return 'c'
        return 's'

    # Sideways
    if a and not d:
        return 'a'

    if d and not a:
        return 'd'

    return 'x'


command_names = {
    'w': "FORWARD",
    's': "BACKWARD",
    'a': "STRAFE LEFT",
    'd': "STRAFE RIGHT",
    'q': "FORWARD LEFT",
    'e': "FORWARD RIGHT",
    'z': "BACKWARD LEFT",
    'c': "BACKWARD RIGHT",
    'j': "ROTATE ANTICLOCKWISE",
    'l': "ROTATE CLOCKWISE",
    'x': "STOP"
}


try:
    while running:

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        if not running:
            break

        keys = pygame.key.get_pressed()

        # Stop if window loses focus
        if pygame.key.get_focused():
            command = get_command(keys)
        else:
            command = 'x'

        # Send commands at 20 Hz
        ser.write(command.encode())

        if command != last_command:
            print(
                f"Command: {command} "
                f"({command_names[command]})"
            )
            last_command = command

        # -------------------------
        # DISPLAY
        # -------------------------

        screen.fill((25, 25, 35))

        title = font.render(
            "ESP32 Robot Controller",
            True,
            (255, 255, 255)
        )

        screen.blit(title, (90, 30))

        movement = font.render(
            command_names[command],
            True,
            (0, 255, 150)
        )

        movement_rect = movement.get_rect(
            center=(250, 140)
        )

        screen.blit(movement, movement_rect)

        controls = [
            "WASD - Move",
            "W+A / W+D - Diagonal",
            "S+A / S+D - Diagonal",
            "J / L - Rotate",
            "SPACE - Stop"
        ]

        for i, line in enumerate(controls):

            text = small_font.render(
                line,
                True,
                (180, 180, 180)
            )

            screen.blit(
                text,
                (140, 210 + i * 25)
            )

        pygame.display.flip()

        clock.tick(20)

finally:
    # Stop robot on exit
    try:
        ser.write(b'x')
        ser.flush()
    finally:
        ser.close()
        pygame.quit()
