import { GameEngine, GameState, SPEED_PRESETS } from './game/engine.js';
import { createRenderer } from './game/render.js';
import { InputManager } from './game/input.js';

const canvas = document.getElementById('game-canvas');
const scoreElement = document.getElementById('current-score');
const bestElement = document.getElementById('best-score');
const overlayElement = document.getElementById('overlay-message');
const startPauseButton = document.getElementById('start-pause-btn');
const restartButton = document.getElementById('restart-btn');
const speedSelect = document.getElementById('speed-select');
const audioToggle = document.getElementById('audio-toggle');

const renderer = createRenderer(canvas);
const soundPlayer = createSoundPlayer();

const engine = new GameEngine({
  gridWidth: 20,
  gridHeight: 15,
  initialSpeedKey: speedSelect.value,
  onScoreChange: updateScore,
  onHighScoreChange: updateHighScore,
  onStateChange: updateStateUI,
  onSoundEvent: (eventName) => soundPlayer.play(eventName),
});

const inputManager = new InputManager({
  onDirection: handleDirection,
  onPauseToggle: handlePauseToggle,
  onStartPause: handleStartPause,
  onRestart: handleRestart,
  onSpeedChange: handleSpeedChange,
  onAudioToggle: handleAudioToggle,
});

inputManager.bindUIElements({
  startPauseBtn: startPauseButton,
  restartBtn: restartButton,
  speedSelect,
  audioToggle,
});

speedSelect.value = engine.getSpeedKey();
handleAudioToggle(audioToggle.checked);

if (engine.isRenderDirty()) {
  renderer.render(engine.getSnapshot());
  engine.markRenderClean();
}

let lastTimestamp = null;
function gameLoop(timestamp) {
  if (lastTimestamp === null) {
    lastTimestamp = timestamp;
  }
  const deltaSeconds = (timestamp - lastTimestamp) / 1000;
  lastTimestamp = timestamp;

  engine.update(deltaSeconds);

  if (engine.isRenderDirty()) {
    renderer.render(engine.getSnapshot());
    engine.markRenderClean();
  }

  window.requestAnimationFrame(gameLoop);
}

window.requestAnimationFrame(gameLoop);

function handleDirection(direction) {
  if (engine.getState() !== GameState.PLAYING) {
    return;
  }
  engine.queueDirection(direction);
}

function handleStartPause() {
  const state = engine.getState();

  if (state === GameState.PLAYING) {
    engine.pause();
  } else if (state === GameState.PAUSED) {
    engine.resume();
  } else {
    engine.start();
  }
}

function handlePauseToggle() {
  engine.togglePause();
}

function handleRestart() {
  engine.reset();
  engine.start();
}

function handleSpeedChange(speedKey) {
  if (!SPEED_PRESETS[speedKey]) {
    return;
  }
  engine.setSpeedKey(speedKey);
}

function handleAudioToggle(enabled) {
  engine.setAudioEnabled(enabled);
  soundPlayer.setEnabled(enabled);
}

function updateScore(score) {
  scoreElement.textContent = score;
}

function updateHighScore(best) {
  bestElement.textContent = best;
}

function updateStateUI(state) {
  switch (state) {
    case GameState.PLAYING:
      startPauseButton.textContent = '暂停';
      hideOverlay();
      break;
    case GameState.PAUSED:
      startPauseButton.textContent = '继续游戏';
      showOverlay('已暂停 · 按 P 键或按钮继续');
      break;
    case GameState.GAME_OVER:
      startPauseButton.textContent = '开始游戏';
      showOverlay('游戏结束 · 按空格或“重新开始”再来一局');
      break;
    case GameState.MENU:
    default:
      startPauseButton.textContent = '开始游戏';
      showOverlay('按空格或“开始游戏”按钮开始');
      break;
  }
}

function showOverlay(message) {
  overlayElement.textContent = message;
  overlayElement.classList.remove('hidden');
}

function hideOverlay() {
  overlayElement.textContent = '';
  overlayElement.classList.add('hidden');
}

function createSoundPlayer() {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  let context = null;
  let enabled = true;

  const shapes = {
    start: { frequency: 420, duration: 0.12, type: 'triangle' },
    eat: { frequency: 780, duration: 0.1, type: 'sine' },
    gameover: { frequency: 180, duration: 0.28, type: 'sawtooth' },
  };

  function ensureContext() {
    if (!AudioCtx) {
      return null;
    }
    if (!context) {
      context = new AudioCtx();
    }
    if (context.state === 'suspended') {
      context.resume();
    }
    return context;
  }

  function play(eventName) {
    if (!enabled) {
      return;
    }

    try {
      const ctx = ensureContext();
      if (!ctx) {
        return;
      }

      const { frequency, duration, type } = shapes[eventName] || shapes.start;
      const oscillator = ctx.createOscillator();
      const gain = ctx.createGain();
      const now = ctx.currentTime;

      oscillator.type = type;
      oscillator.frequency.setValueAtTime(frequency, now);

      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(0.22, now + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);

      oscillator.connect(gain);
      gain.connect(ctx.destination);

      oscillator.start(now);
      oscillator.stop(now + duration + 0.05);
    } catch (error) {
      enabled = false;
    }
  }

  function setEnabled(nextEnabled) {
    enabled = Boolean(nextEnabled);
    if (!context) {
      return;
    }
    if (!enabled && context.state === 'running') {
      context.suspend();
    } else if (enabled && context.state === 'suspended') {
      context.resume();
    }
  }

  return { play, setEnabled };
}
