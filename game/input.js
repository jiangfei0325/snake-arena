const KEY_DIRECTION_MAP = {
  ArrowUp: { x: 0, y: -1 },
  ArrowDown: { x: 0, y: 1 },
  ArrowLeft: { x: -1, y: 0 },
  ArrowRight: { x: 1, y: 0 },
  KeyW: { x: 0, y: -1 },
  KeyS: { x: 0, y: 1 },
  KeyA: { x: -1, y: 0 },
  KeyD: { x: 1, y: 0 },
};

export class InputManager {
  constructor({
    onDirection = () => {},
    onPauseToggle = () => {},
    onStartPause = () => {},
    onRestart = () => {},
    onSpeedChange = () => {},
    onAudioToggle = () => {},
  } = {}) {
    this.handlers = {
      onDirection,
      onPauseToggle,
      onStartPause,
      onRestart,
      onSpeedChange,
      onAudioToggle,
    };

    this.handleKeyDown = this.handleKeyDown.bind(this);
    window.addEventListener('keydown', this.handleKeyDown, { passive: false });
  }

  bindUIElements({ startPauseBtn, restartBtn, speedSelect, audioToggle }) {
    if (startPauseBtn) {
      startPauseBtn.addEventListener('click', () => {
        this.handlers.onStartPause();
      });
    }

    if (restartBtn) {
      restartBtn.addEventListener('click', () => {
        this.handlers.onRestart();
      });
    }

    if (speedSelect) {
      speedSelect.addEventListener('change', (event) => {
        const value = event.target.value;
        this.handlers.onSpeedChange(value);
      });
    }

    if (audioToggle) {
      audioToggle.addEventListener('change', (event) => {
        const { checked } = event.target;
        this.handlers.onAudioToggle(checked);
      });
    }
  }

  handleKeyDown(event) {
    const { code } = event;

    if (KEY_DIRECTION_MAP[code]) {
      event.preventDefault();
      const direction = KEY_DIRECTION_MAP[code];
      this.handlers.onDirection({ ...direction });
      return;
    }

    if (code === 'KeyP') {
      event.preventDefault();
      this.handlers.onPauseToggle();
      return;
    }

    if (code === 'Space' || code === 'Enter') {
      event.preventDefault();
      this.handlers.onStartPause();
      return;
    }

    if (code === 'KeyR') {
      event.preventDefault();
      this.handlers.onRestart();
    }
  }

  destroy() {
    window.removeEventListener('keydown', this.handleKeyDown);
  }
}
