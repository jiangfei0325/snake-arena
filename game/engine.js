import { loadHighScore, saveHighScore } from './storage.js';

export const GameState = Object.freeze({
  MENU: 'menu',
  PLAYING: 'playing',
  PAUSED: 'paused',
  GAME_OVER: 'gameover',
});

export const SPEED_PRESETS = Object.freeze({
  slow: { label: '慢', stepsPerSecond: 6 },
  normal: { label: '中', stepsPerSecond: 10 },
  fast: { label: '快', stepsPerSecond: 14 },
});

const SCORE_PER_FOOD = 10;

export class GameEngine {
  constructor({
    gridWidth = 20,
    gridHeight = 15,
    initialSpeedKey = 'normal',
    onScoreChange = () => {},
    onHighScoreChange = () => {},
    onStateChange = () => {},
    onSoundEvent = () => {},
  } = {}) {
    this.gridWidth = gridWidth;
    this.gridHeight = gridHeight;
    this.onScoreChange = onScoreChange;
    this.onHighScoreChange = onHighScoreChange;
    this.onStateChange = onStateChange;
    this.onSoundEvent = onSoundEvent;

    this.highScore = Math.max(0, loadHighScore());
    this.speedKey = SPEED_PRESETS[initialSpeedKey] ? initialSpeedKey : 'normal';
    this.stepDuration = this.calculateStepDuration(this.speedKey);

    this.audioEnabled = true;
    this.state = GameState.MENU;
    this.renderDirty = true;

    this.reset({ keepState: true });
    this.onHighScoreChange(this.highScore);
    this.emitState();
  }

  calculateStepDuration(speedKey) {
    const preset = SPEED_PRESETS[speedKey] ?? SPEED_PRESETS.normal;
    return 1 / preset.stepsPerSecond;
  }

  reset({ keepState = false } = {}) {
    this.score = 0;
    this.direction = { x: 1, y: 0 };
    this.pendingDirections = [];
    this.accumulator = 0;
    this.snake = this.createInitialSnake();
    this.placeFood();
    this.onScoreChange(this.score);
    this.markDirty();

    if (!keepState) {
      this.setState(GameState.MENU);
    }
  }

  createInitialSnake() {
    const centerX = Math.floor(this.gridWidth / 2);
    const centerY = Math.floor(this.gridHeight / 2);
    return [
      { x: centerX, y: centerY },
      { x: centerX - 1, y: centerY },
      { x: centerX - 2, y: centerY },
    ];
  }

  placeFood() {
    const occupied = new Set(this.snake.map((segment) => `${segment.x},${segment.y}`));
    const freeCells = [];

    for (let y = 0; y < this.gridHeight; y += 1) {
      for (let x = 0; x < this.gridWidth; x += 1) {
        const key = `${x},${y}`;
        if (!occupied.has(key)) {
          freeCells.push({ x, y });
        }
      }
    }

    if (freeCells.length === 0) {
      this.food = null;
      this.markDirty();
      return;
    }

    const index = Math.floor(Math.random() * freeCells.length);
    this.food = freeCells[index];
    this.markDirty();
  }

  start() {
    if (this.state === GameState.PLAYING) {
      return;
    }

    if (this.state === GameState.MENU || this.state === GameState.GAME_OVER) {
      this.reset({ keepState: true });
    }

    this.accumulator = 0;
    this.setState(GameState.PLAYING);
    this.playSound('start');
  }

  pause() {
    if (this.state !== GameState.PLAYING) {
      return;
    }
    this.setState(GameState.PAUSED);
  }

  resume() {
    if (this.state !== GameState.PAUSED) {
      return;
    }
    this.setState(GameState.PLAYING);
  }

  togglePause() {
    if (this.state === GameState.PLAYING) {
      this.pause();
    } else if (this.state === GameState.PAUSED) {
      this.resume();
    }
  }

  setSpeedKey(speedKey) {
    if (!SPEED_PRESETS[speedKey]) {
      return;
    }

    this.speedKey = speedKey;
    this.stepDuration = this.calculateStepDuration(speedKey);
    this.accumulator = 0;
    this.markDirty();
  }

  getSpeedKey() {
    return this.speedKey;
  }

  setAudioEnabled(enabled) {
    this.audioEnabled = Boolean(enabled);
  }

  isAudioEnabled() {
    return this.audioEnabled;
  }

  queueDirection(direction) {
    if (!direction) {
      return;
    }

    const candidate = { x: Math.sign(direction.x), y: Math.sign(direction.y) };
    if (candidate.x === 0 && candidate.y === 0) {
      return;
    }

    const reference =
      this.pendingDirections.length > 0
        ? this.pendingDirections[this.pendingDirections.length - 1]
        : this.direction;

    if (this.isOpposite(candidate, reference)) {
      return;
    }

    this.pendingDirections.push(candidate);
  }

  /**
   * 固定步长更新：累计真实时间，按速度阈值推进逻辑。
   */
  update(deltaSeconds) {
    if (this.state !== GameState.PLAYING) {
      return;
    }

    this.accumulator += deltaSeconds;

    let steps = 0;
    const maxStepsPerFrame = 10;
    while (this.accumulator >= this.stepDuration) {
      this.accumulator -= this.stepDuration;
      const alive = this.advanceSnake();
      steps += 1;

      if (!alive || steps >= maxStepsPerFrame) {
        break;
      }
    }
  }

  advanceSnake() {
    this.consumeQueuedDirection();
    const currentHead = this.snake[0];
    const nextHead = {
      x: currentHead.x + this.direction.x,
      y: currentHead.y + this.direction.y,
    };

    if (this.isCollision(nextHead)) {
      this.handleGameOver();
      return false;
    }

    this.snake.unshift(nextHead);

    const ateFood = this.food && nextHead.x === this.food.x && nextHead.y === this.food.y;
    if (ateFood) {
      this.incrementScore(SCORE_PER_FOOD);
      this.placeFood();
      this.playSound('eat');
    } else {
      this.snake.pop();
    }

    this.markDirty();
    return true;
  }

  consumeQueuedDirection() {
    while (this.pendingDirections.length > 0) {
      const next = this.pendingDirections.shift();
      if (!this.isOpposite(next, this.direction)) {
        this.direction = next;
        break;
      }
    }
  }

  isCollision(point) {
    if (
      point.x < 0 ||
      point.y < 0 ||
      point.x >= this.gridWidth ||
      point.y >= this.gridHeight
    ) {
      return true;
    }

    return this.snake.some(
      (segment) => segment.x === point.x && segment.y === point.y
    );
  }

  incrementScore(amount) {
    this.score += amount;
    this.onScoreChange(this.score);
    if (this.score > this.highScore) {
      this.updateHighScore(this.score);
    }
  }

  updateHighScore(newValue) {
    this.highScore = newValue;
    saveHighScore(this.highScore);
    this.onHighScoreChange(this.highScore);
  }

  handleGameOver() {
    if (this.score > this.highScore) {
      this.updateHighScore(this.score);
    }
    this.setState(GameState.GAME_OVER);
    this.playSound('gameover');
  }

  isOpposite(a, b) {
    return a.x === -b.x && a.y === -b.y;
  }

  setState(newState) {
    if (this.state === newState) {
      return;
    }

    this.state = newState;
    this.markDirty();
    this.emitState();
  }

  getState() {
    return this.state;
  }

  getSnapshot() {
    return {
      gridWidth: this.gridWidth,
      gridHeight: this.gridHeight,
      snake: this.snake.map((segment) => ({ ...segment })),
      food: this.food ? { ...this.food } : null,
      state: this.state,
      score: this.score,
      highScore: this.highScore,
      audioEnabled: this.audioEnabled,
    };
  }

  isRenderDirty() {
    return this.renderDirty;
  }

  markRenderClean() {
    this.renderDirty = false;
  }

  markDirty() {
    this.renderDirty = true;
  }

  emitState() {
    if (typeof this.onStateChange === 'function') {
      this.onStateChange(this.state);
    }
  }

  playSound(eventName) {
    if (!this.audioEnabled || typeof this.onSoundEvent !== 'function') {
      return;
    }

    this.onSoundEvent(eventName);
  }
}
