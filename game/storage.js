const HIGH_SCORE_KEY = 'snake-arena-high-score';

/**
 * 读取本地最高分，若无记录返回 0。
 */
export function loadHighScore() {
  try {
    const value = localStorage.getItem(HIGH_SCORE_KEY);
    const parsed = Number.parseInt(value ?? '', 10);
    return Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

/**
 * 将新的最高分写入 localStorage。
 */
export function saveHighScore(score) {
  try {
    const safeScore = Math.max(0, Math.floor(score));
    localStorage.setItem(HIGH_SCORE_KEY, String(safeScore));
  } catch {
    // 忽略私密模式或存储受限情况下的写入失败
  }
}

export { HIGH_SCORE_KEY };
