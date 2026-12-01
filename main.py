import time
import board
import digitalio
from adafruit_rgb_display import st7789
from PIL import Image, ImageDraw

W = H = 240
FPS = 30
HEAD_Y = 199
MOVE_SPEED = 150   # 초당 이동 거리(픽셀)
BEAM_SPEED = 280

# 공 받기 게임에서 사용한 LCD 설정
cs = digitalio.DigitalInOut(board.CE0)
dc = digitalio.DigitalInOut(board.D25)
rst = digitalio.DigitalInOut(board.D24)
backlight = digitalio.DigitalInOut(board.D26)
backlight.switch_to_output(value=True)

display = st7789.ST7789(
    board.SPI(), width=W, height=H, rotation=180, x_offset=0, y_offset=80,
    cs=cs, dc=dc, rst=rst, baudrate=24000000,
)


def button(pin):
    key = digitalio.DigitalInOut(pin)
    key.switch_to_input(pull=digitalio.Pull.UP)
    return key


left = button(board.D27)
right = button(board.D23)
center = button(board.D4)

image = Image.new("RGB", (W, H))
draw = ImageDraw.Draw(image)


def draw_hero(x):
    # 망토와 몸
    draw.polygon([(x, 208), (x - 17, 231), (x + 17, 231)], fill="#c94754")
    draw.rectangle((x - 7, 211, x + 7, 228), fill="#4879bb")

    # 머리와 반짝이는 하이라이트
    draw.ellipse((x - 11, HEAD_Y, x + 11, HEAD_Y + 19), fill="#ffd4a0")
    draw.ellipse((x - 6, HEAD_Y + 2, x, HEAD_Y + 5), fill="white")
    draw.point((x - 4, HEAD_Y + 11), fill="#292439")
    draw.point((x + 4, HEAD_Y + 11), fill="#292439")


player_x = W / 2
beams = []
was_pressed = False
previous_time = time.monotonic()

try:
    while True:
        frame_start = time.monotonic()
        dt = min(frame_start - previous_time, 0.1)
        previous_time = frame_start

        if not left.value:
            player_x -= MOVE_SPEED * dt
        if not right.value:
            player_x += MOVE_SPEED * dt
        player_x = max(17, min(W - 18, player_x))

        # 기존 빔은 발사된 가로 위치에서 곧장 위로 이동
        beams = [(x, y - BEAM_SPEED * dt) for x, y in beams if y > 0]

        # 가운데 버튼을 새로 누른 순간에만 한 발 발사
        pressed = not center.value
        if pressed and not was_pressed:
            beams.append((round(player_x), HEAD_Y - 1))
        was_pressed = pressed

        draw.rectangle((0, 0, W - 1, H - 1), fill="#101327")
        draw.text((8, 8), "BALD BEAM!", fill="#ffdf73")

        for x, y in beams:
            y = round(y)
            draw.rectangle((x - 2, y - 13, x + 2, y), fill="#ffc83d")
            draw.line((x, y - 13, x, y), fill="white")

        draw_hero(round(player_x))
        display.image(image)

        elapsed = time.monotonic() - frame_start
        time.sleep(max(0, 1 / FPS - elapsed))

except KeyboardInterrupt:
    pass
finally:
    image.paste("black", (0, 0, W, H))
    display.image(image)
    backlight.value = False