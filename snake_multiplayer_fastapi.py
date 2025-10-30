# -*- coding: utf-8 -*-
"""
贪吃蛇多人版（单文件，Python + FastAPI + WebSocket）
----------------------------------------------------
特性：
- 服务器端统一模拟：食品生成、碰撞检测、计分、游戏节拍。
- 多蛇：任意创建不同名字/颜色的蛇；同一页面也能创建多条蛇并切换控制。
- WebSocket 实时广播状态；REST 无需额外依赖（除 FastAPI/uvicorn）。
- 漂亮前端：TailwindCSS + Canvas 渲染，响应式布局，暗色风格。

运行：
  pip install fastapi uvicorn "uvicorn[standard]"
  python snake_multiplayer_fastapi.py
  打开浏览器访问 http://127.0.0.1:8000/

注意：此实现为示例级，可承载数十条蛇/少量连接。若用于公网请在反向代理、限速与鉴权上加强。
"""

import asyncio
import json
import math
import os
import random
import string
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware

# ---------------------- 配置 ----------------------
BOARD_W = 64
BOARD_H = 36
TICK_RATE = 10  # 每秒帧数
FOOD_COUNT = 12
GROWTH_PER_FOOD = 3
MAX_FOOD_SPAWN_TRIES = 100

random.seed()

# ---------------------- 数据结构 ----------------------

Coord = Tuple[int, int]


def gen_id(prefix: str = "s") -> str:
    return prefix + "_" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10))


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


@dataclass
class Snake:
    id: str
    name: str
    color: str
    body: Deque[Coord]
    direction: Coord  # (dx, dy)
    alive: bool = True
    grow: int = 0
    score: int = 0
    owner_conn_ids: Set[str] = field(default_factory=set)  # 哪些连接可以控制这个蛇
    paused: bool = False

    def head(self) -> Coord:
        return self.body[0]


class GameState:
    def __init__(self):
        self.snakes: Dict[str, Snake] = {}
        self.food: Set[Coord] = set()
        self.connections: Dict[str, WebSocket] = {}  # conn_id -> socket
        self.conn_snakes: Dict[str, Set[str]] = {}  # conn_id -> set(snake_id)
        self.running: bool = True
        self.last_tick_ts: float = time.time()

    # ---------- 连接管理 ----------
    async def register(self, ws: WebSocket) -> str:
        conn_id = gen_id("c")
        self.connections[conn_id] = ws
        self.conn_snakes[conn_id] = set()
        return conn_id

    def unregister(self, conn_id: str):
        # 连接断开时，仅移除控制权，不删除蛇
        self.connections.pop(conn_id, None)
        owned = self.conn_snakes.pop(conn_id, set())
        for sid in owned:
            snake = self.snakes.get(sid)
            if snake:
                snake.owner_conn_ids.discard(conn_id)

    # ---------- 蛇/食物 ----------
    def spawn_food(self):
        while len(self.food) < FOOD_COUNT:
            placed = False
            for _ in range(MAX_FOOD_SPAWN_TRIES):
                x = random.randrange(0, BOARD_W)
                y = random.randrange(0, BOARD_H)
                c = (x, y)
                if any(c in s.body for s in self.snakes.values() if s.alive):
                    continue
                if c in self.food:
                    continue
                self.food.add(c)
                placed = True
                break
            if not placed:
                break

    def add_snake(self, name: str, color: str, conn_id: str) -> Snake:
        sid = gen_id("s")
        # 在随机空位置生成，给初始长度 4
        tries = 0
        while True:
            tries += 1
            if tries > MAX_FOOD_SPAWN_TRIES:
                raise RuntimeError("No space to spawn snake")
            x = random.randrange(4, BOARD_W - 4)
            y = random.randrange(4, BOARD_H - 4)
            direction = random.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
            body = deque([(x, y), (x - direction[0], y - direction[1]),
                          (x - 2 * direction[0], y - 2 * direction[1]),
                          (x - 3 * direction[0], y - 3 * direction[1])])
            if not self._collides_with_any(body):
                break
        snake = Snake(id=sid, name=name[:16] or "Snake",
                      color=color if color.startswith("#") else f"#{color}",
                      body=body, direction=direction)
        snake.owner_conn_ids.add(conn_id)
        self.snakes[sid] = snake
        self.conn_snakes.setdefault(conn_id, set()).add(sid)
        return snake

    def _collides_with_any(self, coords: Deque[Coord]) -> bool:
        occupied = set().union(*(set(s.body) for s in self.snakes.values() if s.alive))
        occupied |= self.food
        return any(c in occupied for c in coords)

    def set_direction(self, snake_id: str, new_dir: Coord, conn_id: str):
        s = self.snakes.get(snake_id)
        if not s or not s.alive:
            return
        if conn_id not in s.owner_conn_ids:
            return  # 无控制权限
        # 禁止 180 度掉头
        if (s.direction[0] + new_dir[0] == 0) and (s.direction[1] + new_dir[1] == 0):
            return
        s.direction = new_dir

    def step(self):
        # 先计算所有蛇的下一步位置
        next_heads: Dict[str, Coord] = {}
        # 计算头（只有未暂停的蛇才会移动）
        for sid, s in self.snakes.items():
            if not s.alive or s.paused:
                continue
            hx, hy = s.head()
            dx, dy = s.direction
            nh = (hx + dx, hy + dy)
            next_heads[sid] = nh
        # 处理碰撞与移动
        # 1) 与墙碰撞（仅对移动的蛇）
        for sid, nh in next_heads.items():
            s = self.snakes[sid]
            if not (0 <= nh[0] < BOARD_W and 0 <= nh[1] < BOARD_H):
                s.alive = False
        # 2) 与身体（含其他蛇）碰撞
        body_obstacles = set()
        for s in self.snakes.values():
            if s.alive:
                body = list(s.body)
                if len(body) > 0:
                    if s.paused:
                        body_obstacles |= set(body)  # 暂停时尾巴不动，整体都算障碍
                    else:
                        body_obstacles |= set(body[:-1])
        # 再检查彼此头冲突（只考虑移动的蛇）
        head_counts: Dict[Coord, int] = {}
        for nh in next_heads.values():
            head_counts[nh] = head_counts.get(nh, 0) + 1
        for sid, nh in next_heads.items():
            s = self.snakes[sid]
            if nh in body_obstacles:
                s.alive = False
            if head_counts.get(nh, 0) > 1:
                s.alive = False
        # 移动 & 吃食物（暂停的蛇不移动）
        for sid, s in self.snakes.items():
            if not s.alive:
                continue
            if s.paused:
                continue
            nh = next_heads[sid]
            ate = nh in self.food
            s.body.appendleft(nh)
            if ate:
                self.food.remove(nh)
                s.score += 1
                s.grow += GROWTH_PER_FOOD
            if s.grow > 0:
                s.grow -= 1
            else:
                s.body.pop()
        # 生成食物
        self.spawn_food()

    def snapshot(self):
        # 仅发送必要数据以减小带宽
        return {
            "w": BOARD_W,
            "h": BOARD_H,
            "food": list([list(c) for c in self.food]),
            "snakes": [
                {
                    "id": s.id,
                    "name": s.name,
                    "color": s.color,
                    "alive": s.alive,
                    "paused": s.paused,
                    "score": s.score,
                    "body": [list(p) for p in s.body],
                }
                for s in self.snakes.values()
            ],
            "leaderboard": sorted([
                {"id": s.id, "name": s.name, "score": s.score, "alive": s.alive}
                for s in self.snakes.values()
            ], key=lambda x: (-x["score"], x["name"]))[:10],
        }


STATE = GameState()

# ---------------------- FastAPI ----------------------
app = FastAPI(title="Snake Arena")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def index():
    return HTMLResponse(INDEX_HTML)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    conn_id = await STATE.register(ws)
    try:
        # 初次推送
        await ws.send_json({"type": "hello", "conn_id": conn_id})
        # 主循环：并发接收消息
        recv_task = asyncio.create_task(_recv_loop(ws, conn_id))
        ping_task = asyncio.create_task(_ping_loop(ws))
        while True:
            await asyncio.sleep(0.1)
            if recv_task.done():
                break
            if ping_task.done():
                break
    except WebSocketDisconnect:
        pass
    finally:
        STATE.unregister(conn_id)
        try:
            await ws.close()
        except Exception:
            pass


async def _recv_loop(ws: WebSocket, conn_id: str):
    while True:
        msg = await ws.receive_text()
        data = json.loads(msg)
        t = data.get("type")
        if t == "create_snake":
            name = (data.get("name") or "Snake").strip()[:16]
            color = (data.get("color") or "#22c55e").strip()
            s = STATE.add_snake(name=name, color=color, conn_id=conn_id)
            await ws.send_json({"type": "snake_created", "snake_id": s.id})
        elif t == "turn":
            sid = data.get("snake_id")
            d = data.get("dir")
            m = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
            if d in m:
                STATE.set_direction(sid, m[d], conn_id)
        elif t == "pause":
            sid = data.get("snake_id")
            v = data.get("value")
            s = STATE.snakes.get(sid)
            if s and conn_id in s.owner_conn_ids:
                if isinstance(v, bool):
                    s.paused = v
                else:
                    s.paused = not s.paused
        elif t == "request_state":
            await ws.send_json({"type": "state", "data": STATE.snapshot()})
        # 可扩展更多消息类型


async def _ping_loop(ws: WebSocket):(ws: WebSocket):
    while True:
        await asyncio.sleep(15)
        try:
            await ws.send_json({"type": "ping", "ts": time.time()})
        except Exception:
            break


# ---------------------- 游戏节拍广播任务 ----------------------
async def game_loop():
    tick_dt = 1.0 / TICK_RATE
    while True:
        start = time.time()
        try:
            STATE.step()
            payload = json.dumps({"type": "state", "data": STATE.snapshot()})
            # 广播
            stale = []
            for cid, sock in list(STATE.connections.items()):
                try:
                    await sock.send_text(payload)
                except Exception:
                    stale.append(cid)
            for cid in stale:
                STATE.unregister(cid)
        except Exception as e:
            # 为了稳健，不让异常中断循环
            print("[game_loop] error:", e)
        elapsed = time.time() - start
        await asyncio.sleep(max(0, tick_dt - elapsed))


@app.on_event("startup")
async def on_startup():
    # 初始生成一些食物
    STATE.spawn_food()
    asyncio.create_task(game_loop())


# ---------------------- 前端 HTML（Tailwind + Canvas） ----------------------
INDEX_HTML = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Snake Arena · 贪吃蛇竞技场</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root { color-scheme: dark; }
    body { background: radial-gradient(1200px 600px at 20% 10%, #0b1324 0%, #05070f 60%, #04050b 100%); }
    canvas { image-rendering: pixelated; }
  </style>
</head>
<body class="min-h-screen text-slate-100">
  <div class="max-w-7xl mx-auto p-4">
    <header class="flex items-center justify-between mb-4">
      <h1 class="text-2xl md:text-3xl font-semibold tracking-tight bg-clip-text text-transparent bg-gradient-to-r from-emerald-400 to-cyan-400">🐍 Snake Arena · 贪吃蛇竞技场</h1>
      <div class="text-xs opacity-80">WASD / 方向键 控制 · 支持创建多条蛇</div>
    </header>

    <!-- 新布局：标题 / 计分 / 画布 / 控制 / 说明 -->
    <section class="bg-white/5 backdrop-blur rounded-2xl p-4 shadow-lg ring-1 ring-white/10 mb-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="text-lg font-medium">分数：<span id="hudScore">0</span></div>
        <div class="text-lg font-medium">最高分：<span id="hudHigh">0</span></div>
        <div class="text-lg font-medium">难度：<span id="hudDiff">中</span></div>
      </div>
    </section>

    <section class="mb-4">
      <div class="relative bg-black/30 rounded-2xl p-3 shadow-xl ring-1 ring-white/10">
        <canvas id="board_old" class="w-full h-[60vh] rounded-xl bg-[#0b1220]"></canvas>
        <div class="absolute left-3 top-3 text-xs text-white/70">连接：<span id="conn"></span></div>
      </div>
    </section>

    <section class="bg-white/5 backdrop-blur rounded-2xl p-4 shadow-lg ring-1 ring-white/10 mb-4">
      <div class="flex flex-wrap items-center gap-3">
        <button id="btnStart" class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-black font-medium shadow">开始</button>
        <button id="btnPause" class="px-4 py-2 rounded-xl bg-white/10 hover:bg-white/20 border border-white/10">暂停</button>
        <button id="btnRestart" class="px-4 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-black font-medium shadow">重新开始</button>
      </div>
    </section>

    <section class="bg-white/5 backdrop-blur rounded-2xl p-4 shadow-lg ring-1 ring-white/10 mb-2">
      <h2 class="text-lg font-medium mb-2">操作说明</h2>
      <ul class="list-disc pl-6 space-y-1 text-sm text-white/80">
        <li>WASD 或 方向键：控制移动</li>
        <li>空格键：暂停/继续</li>
        <li>开始：创建一条新蛇（随机颜色）并开始游戏</li>
        <li>重新开始：重新创建一条新蛇并切换控制</li>
      </ul>
    </section>

    <div class="hidden">
      <!-- 左侧：控制台 -->
      <section class="lg:col-span-1 space-y-4">
        <div class="bg-white/5 backdrop-blur rounded-2xl p-4 shadow-lg ring-1 ring-white/10">
          <h2 class="text-lg font-medium mb-3">创建新蛇</h2>
          <form id="create-form" class="space-y-3">
            <div>
              <label class="text-sm opacity-80">名字</label>
              <input id="name" class="mt-1 w-full rounded-xl bg-white/10 border border-white/10 px-3 py-1.5 text-sm outline-none focus:ring-2 focus:ring-emerald-400" placeholder="比如：小绿" maxlength="16" />
            </div>
            <div>
              <label class="text-sm opacity-80">颜色</label>
              <div class="flex items-center gap-2 mt-1">
                <input id="color" type="color" value="#22c55e" class="h-8 w-14 rounded overflow-hidden border border-white/10" />
                <input id="colorHex" class="flex-1 rounded-xl bg-white/10 border border-white/10 px-3 py-1.5 text-sm" value="#22c55e" />
              </div>
            </div>
            <button class="w-full py-2 text-sm rounded-2xl bg-gradient-to-r from-emerald-500 to-cyan-500 hover:from-emerald-400 hover:to-cyan-400 shadow-lg shadow-emerald-900/30">创建</button>
          </form>
        </div>

        <div class="bg-white/5 rounded-2xl p-4 shadow-lg ring-1 ring-white/10">
          <h2 class="text-lg font-medium mb-2">我控制的蛇</h2>
          <div id="my-snakes" class="space-y-2 text-sm"></div>
        </div>

        <div class="bg-white/5 rounded-2xl p-4 shadow-lg ring-1 ring-white/10">
          <h2 class="text-lg font-medium mb-2">排行榜</h2>
          <ol id="leaderboard" class="text-sm space-y-1"></ol>
        </div>
      </section>

      <!-- 右侧：游戏画布 -->
      <section class="lg:col-span-3">
        <div class="relative bg-black/30 rounded-2xl p-3 shadow-xl ring-1 ring-white/10">
          <canvas id="board_old" class="w-full h-[60vh] rounded-xl bg-[#0b1220]"></canvas>
          <div class="absolute left-3 top-3 text-xs text-white/70">连接：<span id="conn"></span></div>
          <div class="absolute right-3 top-3 flex items-center gap-2 text-xs text-white/70">
            <span>选择控制：<span id="current"></span></span>
            <button id="pauseBtn" class="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 border border-white/10">暂停</button>
          </div>
        </div>
      </section>
    </div>
  </div>

  <script>
    let pauseBtn = null;
    const WS_URL = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws';

    const board = document.getElementById('board_old');
    pauseBtn = document.getElementById('pauseBtn');
    const ctx = board.getContext('2d');
    let gridW = 64, gridH = 36; // 会被状态覆盖
    let state = null;
    let myConnId = null;
    let mySnakes = []; // {id,name,color}
    let currentSnakeId = null;
    let cellSize = 20; // 动态缩放

    // 自适应 canvas 尺寸
    function resizeCanvas() {
      const padding = 24; // 容器内边距
      const container = board.parentElement;
      const w = container.clientWidth - padding;
      const h = Math.max(360, window.innerHeight * 0.6) - padding;
      const cell = Math.floor(Math.min(w / gridW, h / gridH));
      cellSize = Math.max(8, cell);
      board.width = gridW * cellSize;
      board.height = gridH * cellSize;
    }
    window.addEventListener('resize', resizeCanvas);

    // WebSocket 连接
    const ws = new WebSocket(WS_URL);
    ws.onopen = () => console.log('ws open');
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'hello') {
        myConnId = msg.conn_id;
        document.getElementById('conn').textContent = myConnId;
        ws.send(JSON.stringify({type:'request_state'}));
      } else if (msg.type === 'snake_created') {
        currentSnakeId = msg.snake_id;
        renderMySnakes();
      } else if (msg.type === 'state') {
        state = msg.data;
        gridW = state.w; gridH = state.h;
        resizeCanvas();
        render();
        renderLeaderboard();
        renderMySnakes();
        updatePauseUI();
      }
    };

    // 控制：键盘
    const keyMap = {
      'ArrowUp': 'up', 'KeyW': 'up',
      'ArrowDown': 'down', 'KeyS': 'down',
      'ArrowLeft': 'left', 'KeyA': 'left',
      'ArrowRight': 'right', 'KeyD': 'right',
    };
    window.addEventListener('keydown', (e) => {
      if (e.code === 'Space') { e.preventDefault(); togglePause(); return; }
      const dir = keyMap[e.code];
      if (!dir || !currentSnakeId) return;
      ws.send(JSON.stringify({type:'turn', snake_id: currentSnakeId, dir}));
    });

    // 创建蛇表单
    const form = document.getElementById('create-form');
    const colorInput = document.getElementById('color');
    const colorHex = document.getElementById('colorHex');
    colorInput.addEventListener('input', () => colorHex.value = colorInput.value);
    colorHex.addEventListener('input', () => colorInput.value = colorHex.value);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const name = document.getElementById('name').value || 'Snake';
      const color = colorHex.value || '#22c55e';
      ws.send(JSON.stringify({type:'create_snake', name, color}));
      document.getElementById('name').value = '';
    });

    if (pauseBtn) {
      pauseBtn.onclick = () => togglePause();
    }

    // 渲染我的蛇列表
    function renderMySnakes(){
      if (!state) return;
      const mine = [];
      for (const s of state.snakes) {
        mine.push({id:s.id, name:s.name, color:s.color, alive:s.alive, paused: s.paused});
      }
      mySnakes = mine;
      const ctn = document.getElementById('my-snakes');
      ctn.innerHTML = '';
      for (const s of mine) {
        const btn = document.createElement('button');
        btn.className = 'w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10';
        btn.innerHTML = `<span class="flex items-center gap-2"><span class="inline-block w-3 h-3 rounded-full" style="background:${s.color}"></span>${s.name}</span><span class="text-xs ${s.alive? 'text-emerald-400' : 'text-red-400'}">${s.alive? (s.paused? '暂停' : '存活') : '阵亡'}</span>`
        btn.onclick = () => { currentSnakeId = s.id; renderCurrent(); };
        ctn.appendChild(btn);
      }
      renderCurrent();
    }

    function renderCurrent(){
      const cur = document.getElementById('current');
      const s = mySnakes.find(x=>x.id===currentSnakeId);
      cur.textContent = s? `${s.name}` : '未选择';
      updatePauseUI();
    }` : '未选择';
    }

    // 渲染排行榜
    function renderLeaderboard(){
      const el = document.getElementById('leaderboard');
      el.innerHTML = '';
      if (!state) return;
      state.leaderboard.forEach((r, i) => {
        const li = document.createElement('li');
        li.className = 'flex items-center justify-between bg-white/5 border border-white/10 rounded-xl px-3 py-1.5';
        const snake = state.snakes.find(s=>s.id===r.id);
        const dot = snake ? `<span class="inline-block w-2 h-2 rounded-full mr-2" style="background:${snake.color}"></span>` : '';
        li.innerHTML = `<span class="truncate">${i+1}. ${dot}${r.name}</span><span class="text-emerald-300">${r.score}</span>`;
        el.appendChild(li);
      });
    }

    // 画面渲染
    function render(){
      if (!state) return;
      const pausedNow = isCurrentPaused();
      if (!state) return;
      // 背景棋盘
      ctx.clearRect(0,0,board.width, board.height);
      const cs = cellSize;
      // 网格背景
      ctx.fillStyle = '#0b1220';
      ctx.fillRect(0,0,board.width, board.height);
      ctx.strokeStyle = 'rgba(255,255,255,0.04)';
      ctx.lineWidth = 1;
      for (let x=0; x<=gridW; x++) {
        ctx.beginPath();
        ctx.moveTo(x*cs+0.5, 0);
        ctx.lineTo(x*cs+0.5, gridH*cs);
        ctx.stroke();
      }
      for (let y=0; y<=gridH; y++) {
        ctx.beginPath();
        ctx.moveTo(0, y*cs+0.5);
        ctx.lineTo(gridW*cs, y*cs+0.5);
        ctx.stroke();
      }

      // 食物
      for (const f of state.food){
        const [fx, fy] = f;
        drawFood(fx, fy);
      }
      // 蛇
      for (const s of state.snakes){
        drawSnake(s);
      }
      // 暂停遮罩
      if (pausedNow) {
        ctx.fillStyle = 'rgba(0,0,0,0.45)';
        ctx.fillRect(0,0,board.width, board.height);
        ctx.fillStyle = '#ffffff';
        ctx.font = `${Math.max(16, Math.floor(cellSize*1.2))}px ui-sans-serif,system-ui`;
        ctx.textAlign = 'center';
        ctx.fillText('已暂停 · 按 Space 继续', board.width/2, board.height/2);
      }
    }

    function drawFood(x, y){
      const cs = cellSize; const r = Math.floor(cs*0.35);
      const cx = x*cs + cs/2; const cy = y*cs + cs/2;
      const grd = ctx.createRadialGradient(cx, cy, 1, cx, cy, r);
      grd.addColorStop(0, '#fffbeb');
      grd.addColorStop(1, '#f59e0b');
      ctx.fillStyle = grd;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI*2);
      ctx.fill();
      // 高光
      ctx.fillStyle = 'rgba(255,255,255,0.6)';
      ctx.beginPath(); ctx.arc(cx - r/3, cy - r/3, r/4, 0, Math.PI*2); ctx.fill();
    }

    function drawSnake(s){
      const cs = cellSize;
      const body = s.body;
      if (!body || body.length === 0) return;
      // 身体
      for (let i=body.length-1; i>=0; i--){
        const [x,y] = body[i];
        const t = i / Math.max(1, body.length-1);
        const shade = lerpColor('#0ea5e9', s.color, 1 - t*0.8);
        drawRoundedRect(x*cs+2, y*cs+2, cs-4, cs-4, Math.min(8, Math.floor(cs/3)), shade);
      }
      // 头部
      const [hx, hy] = body[0];
      drawRoundedRect(hx*cs+1, hy*cs+1, cs-2, cs-2, Math.min(10, Math.floor(cs/2.6)), s.color);
      // 眼睛
      ctx.fillStyle = 'rgba(255,255,255,0.9)';
      const eye = Math.max(2, Math.floor(cs/7));
      ctx.fillRect(hx*cs + Math.floor(cs*0.25), hy*cs + Math.floor(cs*0.3), eye, eye);
      ctx.fillRect(hx*cs + Math.floor(cs*0.6), hy*cs + Math.floor(cs*0.3), eye, eye);
      // 名字
      ctx.fillStyle = 'rgba(255,255,255,0.7)';
      ctx.font = `${Math.max(10, Math.floor(cs*0.5))}px ui-sans-serif,system-ui`;
      ctx.textAlign = 'center';
      ctx.fillText(s.name, hx*cs + cs/2, hy*cs - 4);
    }

    function drawRoundedRect(x, y, w, h, r, color){
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(x+r, y);
      ctx.arcTo(x+w, y, x+w, y+h, r);
      ctx.arcTo(x+w, y+h, x, y+h, r);
      ctx.arcTo(x, y+h, x, y, r);
      ctx.arcTo(x, y, x+w, y, r);
      ctx.closePath();
      ctx.fill();
    }

    function lerpColor(a, b, t){
      const pa = [parseInt(a.slice(1,3),16), parseInt(a.slice(3,5),16), parseInt(a.slice(5,7),16)];
      const pb = [parseInt(b.slice(1,3),16), parseInt(b.slice(3,5),16), parseInt(b.slice(5,7),16)];
      const pc = [
        Math.round(pa[0] + (pb[0]-pa[0])*t),
        Math.round(pa[1] + (pb[1]-pa[1])*t),
        Math.round(pa[2] + (pb[2]-pa[2])*t)
      ];
      return `rgb(${pc[0]},${pc[1]},${pc[2]})`;
    }

    // 暂停相关
    function isCurrentPaused(){
      if (!state || !currentSnakeId) return false;
      const s = state.snakes.find(x=>x.id===currentSnakeId);
      return s ? !!s.paused : false;
    }
    function togglePause(value){
      if (!currentSnakeId) return;
      ws.send(JSON.stringify({type:'pause', snake_id: currentSnakeId, value}));
    }
    function updatePauseUI(){
      if (!pauseBtn) return;
      pauseBtn.textContent = isCurrentPaused() ? '继续' : '暂停';
    }
    </script>
</body>
</html>
"""
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("snake_multiplayer_fastapi:app", host="0.0.0.0", port=8001, reload=False)
