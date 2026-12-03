import math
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
MAX_ENERGY = 10
RECHARGE_SECONDS = 2.0
HUD_HEIGHT = 24
ORB_RADIUS = 4
ORB_SPEED = {1: 72, 2: 90, 3: 110}          # 단계별 구체 속도(픽셀/초)
ORB_INTERVAL = {1: 1.6, 2: 1.2, 3: 0.9}     # 단계별 발사 간격(초)
PHASE_POINTS = 100
BOSS_BONUS = 200
LIGHT_INTERVAL = 5.0
LIGHT_PATTERN = (
    (48, 1),   # 왼쪽 작은 구체
    (192, 1),  # 오른쪽 작은 구체
    (120, 2),  # 가운데 큰 구체
)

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
fire_button = button(board.D6)
blast_button = button(board.D5)  # BCM GPIO5
up = button(board.D17)
down = button(board.D22)

image = Image.new("RGB", (W, H))
draw = ImageDraw.Draw(image)


def draw_hero(x, y):
    draw.polygon([(x, y + 9), (x - 17, y + 32), (x + 17, y + 32)],
                 fill="#c94754")
    draw.rectangle((x - 7, y + 12, x + 7, y + 29), fill="#4879bb")
    draw.ellipse((x - 11, y, x + 11, y + 19), fill="#ffd4a0")
    draw.ellipse((x - 6, y + 2, x, y + 5), fill="white")
    draw.point((x - 4, y + 11), fill="#292439")
    draw.point((x + 4, y + 11), fill="#292439")


def draw_energy(energy):
    draw.rectangle((0, 0, W - 1, HUD_HEIGHT - 1), fill="#101327")
    for i in range(MAX_ENERGY):
        x = 4 + i * 13
        color = "#ffd54a" if i < energy else "#303548"
        draw.rectangle((x, 3, x + 11, 20), fill=color, outline="#fff09c" if i < energy else "#625d51")


def difficulty(stage):
    # 1스테이지는 원래 속도, 이후에는 두 배에 점점 가까워진다.
    return 1 + (stage - 1) / (stage + 3)


# Columns give the items in phases 1 and 2. Repeat after three stages.
STAGE_DROPS = (("shield", "prism"), ("blast", "shield"), ("prism", "blast"))


def make_enemies(phase, stage):
    if phase == 1:
        positions = [70, 170]
        hp, speed, is_boss = 1, 38, False
    elif phase == 2:
        positions = [45, 120, 195]
        hp, speed, is_boss = 2, 52, False
    else:
        positions = [W // 2]
        hp, speed, is_boss = 8, 65, True

    speed *= difficulty(stage)
    enemies = []
    # Phase 1: left spawn. Phase 2: middle spawn. Boss: no drop.
    for index, x in enumerate(positions):
        drop_item = None
        if phase < 3 and index == phase - 1:
            drop_item = STAGE_DROPS[(stage - 1) % len(STAGE_DROPS)][phase - 1]
        enemies.append({
            "x": float(x),
            "y": 70,
            "vx": speed,
            "hp": hp,
            "max_hp": hp,
            "boss": is_boss,
            "drop_item": drop_item,
            "rx": 19 if is_boss else 10,  # 몸통 가로 반지름
            "ry": 15 if is_boss else 9,   # 몸통 세로 반지름
        })
    return enemies


def move_enemies(enemies, dt):
    for enemy in enemies:
        x = enemy["x"] + enemy["vx"] * dt
        left_edge = enemy["rx"] + 2
        right_edge = W - 1 - left_edge

        if x <= left_edge or x >= right_edge:
            enemy["vx"] *= -1
        enemy["x"] = max(left_edge, min(right_edge, x))


def draw_enemy(enemy):
    x, y = round(enemy["x"]), enemy["y"]
    rx, ry = enemy["rx"], enemy["ry"]

    if enemy["boss"]:
        # 머리 양쪽에 뿔을 그려서 작은 LCD에서도 보스를 구별할 수 있게 한다.
        draw.polygon([(x - 16, y - 7), (x - 17, y - 22), (x - 5, y - 12)],
                     fill="#ffbc67")
        draw.polygon([(x + 16, y - 7), (x + 17, y - 22), (x + 5, y - 12)],
                     fill="#ffbc67")
        body_color = "#a13254"
    else:
        body_color = "#7363b5" if enemy["drop_item"] else "#67428c"

    draw.ellipse((x - rx, y - ry, x + rx, y + ry),
                 fill=body_color, outline="#d5a6ff")
    draw.rectangle((x - 6, y - 2, x - 3, y), fill="white")
    draw.rectangle((x + 3, y - 2, x + 6, y), fill="white")

    if enemy["max_hp"] > 1:
        bar_y = y + ry + 4
        bar_width = rx * 2
        hp_width = round(bar_width * enemy["hp"] / enemy["max_hp"])
        draw.rectangle((x - rx, bar_y, x + rx - 1, bar_y + 2), fill="#49374c")
        draw.rectangle((x - rx, bar_y, x - rx + hp_width - 1, bar_y + 2),
                       fill="#ff7070")
        

def fire_dark_orb(enemy, player_x, player_y, phase, stage):
    # 적 몸통 아래에서 출발해 주인공 몸의 중앙을 겨냥한다.
    x = enemy["x"]
    y = enemy["y"] + enemy["ry"] + ORB_RADIUS
    dx = player_x - x
    dy = (player_y + 15) - y
    distance = (dx * dx + dy * dy) ** 0.5

    if distance == 0:
        dx, dy, distance = 0, 1, 1

    speed = ORB_SPEED[phase] * difficulty(stage)
    return (x, y, dx / distance * speed, dy / distance * speed)


def orb_hits_hero(x, y, player_x, player_y, radius=ORB_RADIUS):
    nearest_x = max(player_x - 10, min(x, player_x + 10))
    nearest_y = max(player_y, min(y, player_y + 29))
    return (x - nearest_x) ** 2 + (y - nearest_y) ** 2 <= radius ** 2


ITEM_TYPES = ("shield", "blast", "prism")


def damage_enemy(enemy, enemies, drops):
    enemy["hp"] -= 1
    if enemy["hp"] > 0:
        return
    enemies.remove(enemy)
    if enemy["drop_item"]:
        drops.append((enemy["drop_item"], enemy["x"], enemy["y"]))


def draw_item(kind, x, y):
    x, y = round(x), round(y)
    if kind == "shield":
        draw.polygon([(x-6,y-6),(x+6,y-6),(x+5,y+2),(x,y+7),(x-5,y+2)],
                     fill="#2985ba", outline="#a4efff")
    elif kind == "blast":
        draw.polygon([(x,y-7),(x+2,y-2),(x+7,y),(x+2,y+2),
                      (x,y+7),(x-2,y+2),(x-7,y),(x-2,y-2)],
                     fill="#ff953d", outline="#fff1aa")
    else:
        draw.line((x-10,y+1,x-4,y+1), fill="white")
        draw.polygon([(x,y-7),(x-5,y+5),(x+5,y+5)],
                     fill="#947ac3", outline="#ebedff")
        for offset, color in [(-4,"#ff716e"),(0,"#76efaa"),(4,"#78acff")]:
            draw.line((x+3,y+1,x+10,y+1+offset), fill=color)


def update_reflections(reflections, enemies, drops, dt):
    moving = []
    for x, y in reflections:
        if not enemies:
            break
        target = min(enemies, key=lambda e: math.hypot(e["x"]-x, e["y"]-y))
        dx, dy = target["x"] - x, target["y"] - y
        distance = math.hypot(dx, dy)
        step = BEAM_SPEED * dt
        if distance <= step + target["ry"]:
            damage_enemy(target, enemies, drops)
        else:
            moving.append((x + step * dx / distance, y + step * dy / distance))
    return moving


player_x = W / 2
player_y = HEAD_Y
energy = MAX_ENERGY
beams = []
stage = 1
phase = 1
score = 0
enemies = make_enemies(phase, stage)
inventory = dict.fromkeys(ITEM_TYPES, 0)  # prism counts remaining spread shots
drops = []
reflections = []
blast_ring = None
blast_was_pressed = not blast_button.value
was_pressed = False
previous_time = time.monotonic()
next_recharge = previous_time + RECHARGE_SECONDS
dark_orbs = []
shooter_index = 0
next_orb_time = time.monotonic() + ORB_INTERVAL[phase] / difficulty(stage)
light_orbs = []
light_index = 0
next_light_time = time.monotonic() + LIGHT_INTERVAL

try:
    while True:
        frame_start = time.monotonic()
        dt = min(frame_start - previous_time, 0.1)
        previous_time = frame_start
        dx = int(not right.value) - int(not left.value)
        dy = int(not down.value) - int(not up.value)
        distance = MOVE_SPEED * dt
        if dx and dy:
            distance /= 2 ** 0.5

        player_x = max(17, min(W - 18, player_x + dx * distance))
        player_y = max(HUD_HEIGHT, min(H - 33, player_y + dy * distance))

        move_enemies(enemies, dt)

        moving_drops = []
        for kind, x, y in drops:
            y += 48 * dt
            if (x - player_x) ** 2 + (y - player_y - 8) ** 2 <= 16 ** 2:
                inventory[kind] += 3 if kind == "prism" else 1
            elif y - 8 < H:
                moving_drops.append((kind, x, y))
        drops = moving_drops

        blast_pressed = not blast_button.value
        if blast_pressed and not blast_was_pressed and inventory["blast"]:
            inventory["blast"] -= 1
            blast_ring = (player_x, player_y + 8, frame_start)
            dark_orbs.clear()
            next_orb_time = frame_start + ORB_INTERVAL[phase] / difficulty(stage)
            for enemy in enemies.copy():
                damage_enemy(enemy, enemies, drops)
        blast_was_pressed = blast_pressed
        reflections = update_reflections(reflections, enemies, drops, dt)

        pressed = not fire_button.value
        if enemies and pressed and not was_pressed and energy > 1:
            angles = (0,)
            if inventory["prism"]:
                inventory["prism"] -= 1
                angles = (-25, 0, 25)
            for angle in angles:
                a = math.radians(angle)
                beams.append((player_x, player_y - 1, math.sin(a), -math.cos(a)))
            energy -= 1
            next_recharge = frame_start + RECHARGE_SECONDS
        was_pressed = pressed

        remaining_beams = []
        for old_x, old_y, ux, uy in beams:
            beam_x = old_x + ux * BEAM_SPEED * dt
            new_y = old_y + uy * BEAM_SPEED * dt
            hit_enemy = None

            for enemy in enemies:
                # 빔의 폭은 좌우 2픽셀이고, 앞쪽 끝은 기준점보다 13픽셀 위다.
                overlaps_x = abs(beam_x - enemy["x"]) <= enemy["rx"] + 2
                enemy_top = enemy["y"] - enemy["ry"]
                enemy_bottom = enemy["y"] + enemy["ry"]
                crosses_enemy = new_y - 13 <= enemy_bottom and old_y >= enemy_top

                if overlaps_x and crosses_enemy:
                    hit_enemy = enemy
                    break

            if hit_enemy is not None:
                damage_enemy(hit_enemy, enemies, drops)
            elif new_y >= HUD_HEIGHT and -5 <= beam_x <= W + 5:
                remaining_beams.append((beam_x, new_y, ux, uy))

        beams = remaining_beams

        if not enemies:
            dark_orbs.clear()
            score += PHASE_POINTS
            if phase == 3:
                score += BOSS_BONUS
                stage += 1
                phase = 1
            else:
                phase += 1
            enemies = make_enemies(phase, stage)
            beams.clear()
            reflections.clear()
            shooter_index = 0
            next_orb_time = frame_start + ORB_INTERVAL[phase] / difficulty(stage)

        # 살아 있는 적 중 한 마리가 발사하고 다음 적에게 차례를 넘긴다.
        if enemies and frame_start >= next_orb_time:
            shooter = enemies[shooter_index % len(enemies)]
            dark_orbs.append(fire_dark_orb(shooter, player_x, player_y, phase, stage))
            shooter_index += 1
            next_orb_time = frame_start + ORB_INTERVAL[phase] / difficulty(stage)

        if enemies and frame_start >= next_light_time:
            x, amount = LIGHT_PATTERN[light_index]
            radius = 8 if amount == 2 else 5
            y = HUD_HEIGHT + radius
            light_orbs.append((x, y, radius, amount))

            light_index = (light_index + 1) % len(LIGHT_PATTERN)
            next_light_time += LIGHT_INTERVAL

        remaining_orbs = []
        for x, y, vx, vy in dark_orbs:
            x += vx * dt
            y += vy * dt

            if orb_hits_hero(x, y, player_x, player_y):
                if inventory["shield"]:
                    inventory["shield"] -= 1
                    reflections.append((x, y))
                    continue
                energy = max(0, energy - 1)
                next_recharge = frame_start + RECHARGE_SECONDS
                continue  # 맞은 구체는 사라져서 다음 프레임에 또 피해를 주지 않는다.

            if -ORB_RADIUS <= x < W + ORB_RADIUS and HUD_HEIGHT - ORB_RADIUS <= y < H + ORB_RADIUS:
                remaining_orbs.append((x, y, vx, vy))

        dark_orbs = remaining_orbs

        remaining_light_orbs = []
        if enemies and energy > 0:
            for x, y, radius, amount in light_orbs:
                y += 55 * dt  # 초당 55픽셀씩 아래로 이동

                if orb_hits_hero(x, y, player_x, player_y, radius):
                    energy = min(MAX_ENERGY, energy + amount)
                elif y - radius < H:
                    remaining_light_orbs.append((x, y, radius, amount))

        light_orbs = remaining_light_orbs

        if energy == 0:
            draw.rectangle((0, 0, W - 1, H - 1), fill="#101327")
            draw_energy(0)
            draw.text((90, 110), "GAME OVER", fill="#ff7070")
            draw.text((75, 132), f"SCORE {score}", fill="#ffdf73")
            display.image(image)

            # 결과 화면을 유지한다. Ctrl+C를 누르면 기존 종료 코드가 실행된다.
            while True:
                time.sleep(0.2)

        if energy < MAX_ENERGY and frame_start >= next_recharge:
            energy += 1
            next_recharge = frame_start + RECHARGE_SECONDS

        draw.rectangle((0, 0, W - 1, H - 1), fill="#101327")
        for x, y, ux, uy in beams:
            draw.line((x, y, x+13*ux, y+13*uy), fill="#ffc83d", width=4)
            draw.line((x, y, x+13*ux, y+13*uy), fill="white")
        for kind, x, y in drops:
            draw_item(kind, x, y)
        for x, y in reflections:
            draw.ellipse((x-4,y-4,x+4,y+4), fill="#abf6ff")
        if blast_ring is not None:
            x, y, start = blast_ring
            radius = int((frame_start - start) * 780) + 4
            if radius < 345:
                draw.ellipse((x-radius,y-radius,x+radius,y+radius),
                             outline="#ffcc66", width=3)
            else:
                blast_ring = None

        for enemy in enemies:
            draw_enemy(enemy)

        for x, y, vx, vy in dark_orbs:
            x, y = round(x), round(y)
            r = ORB_RADIUS
            draw.ellipse((x - r, y - r, x + r, y + r),
                         fill="#722da8", outline="#e4aaff")
            draw.point((x - 1, y - 1), fill="white")

        for x, y, radius, amount in light_orbs:
            y = round(y)
            draw.ellipse(
                (x - radius, y - radius, x + radius, y + radius),
                fill="#ffbd26", outline="#fff29a"
            )
            if amount == 2:
                draw.line((x - 3, y, x + 3, y), fill="white", width=2)
                draw.line((x, y - 3, x, y + 3), fill="white", width=2)
            else:
                draw.point((x - 1, y - 1), fill="white")
                
        if inventory["shield"]:
            draw.ellipse((player_x-16,player_y-5,player_x+16,player_y+28),
                         outline="#89e8ff", width=2)
        draw_hero(round(player_x), round(player_y))
        draw_energy(energy)
        for index, kind in enumerate(ITEM_TYPES):
            x = 145 + index * 35
            draw_item(kind, x, 11)
            count = inventory[kind]
            label = str(count) if count < 100 else "99+"
            draw.text((x+10, 6), label, fill="white")

        phase_text = "BOSS 3/3" if phase == 3 else f"WAVE {phase}/3"
        draw.text((6, HUD_HEIGHT + 2), f"ST {stage}  {phase_text}", fill="white")
        draw.text((150, HUD_HEIGHT + 2), f"SCORE {score}", fill="#ffdf73")

        display.image(image)
        
        elapsed = time.monotonic() - frame_start
        time.sleep(max(0, 1 / FPS - elapsed))

except KeyboardInterrupt:
    pass
finally:
    image.paste("black", (0, 0, W, H))
    display.image(image)
    backlight.value = False
