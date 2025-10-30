import { GameState } from './engine.js';

export function createRenderer(canvas) {
  const context = canvas.getContext('2d');
  context.imageSmoothingEnabled = false;

  const palette = {
    background: '#0b141d',
    grid: '#16212d',
    snakeBody: '#4fd18b',
    snakeHead: '#a0f4d9',
    food: '#ff6b6b',
    stateTint: 'rgba(10, 16, 22, 0.45)',
  };

  function render(snapshot) {
    if (!snapshot) {
      return;
    }

    const { gridWidth, gridHeight, snake, food, state } = snapshot;
    const cellWidth = canvas.width / gridWidth;
    const cellHeight = canvas.height / gridHeight;

    context.fillStyle = palette.background;
    context.fillRect(0, 0, canvas.width, canvas.height);

    drawGrid(gridWidth, gridHeight, cellWidth, cellHeight);
    drawFood(food, cellWidth, cellHeight);
    drawSnake(snake, cellWidth, cellHeight);

    if (state !== GameState.PLAYING) {
      context.save();
      context.fillStyle = palette.stateTint;
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.restore();
    }
  }

  function drawGrid(columns, rows, cellWidth, cellHeight) {
    context.save();
    context.strokeStyle = palette.grid;
    context.lineWidth = 1;
    context.beginPath();

    for (let x = 1; x < columns; x += 1) {
      const px = Math.floor(x * cellWidth) + 0.5;
      context.moveTo(px, 0);
      context.lineTo(px, canvas.height);
    }

    for (let y = 1; y < rows; y += 1) {
      const py = Math.floor(y * cellHeight) + 0.5;
      context.moveTo(0, py);
      context.lineTo(canvas.width, py);
    }

    context.stroke();
    context.restore();
  }

  function drawSnake(segments, cellWidth, cellHeight) {
    if (!segments || segments.length === 0) {
      return;
    }

    segments.forEach((segment, index) => {
      const x = Math.floor(segment.x * cellWidth);
      const y = Math.floor(segment.y * cellHeight);
      context.fillStyle = index === 0 ? palette.snakeHead : palette.snakeBody;
      context.fillRect(x + 1, y + 1, cellWidth - 2, cellHeight - 2);
    });
  }

  function drawFood(food, cellWidth, cellHeight) {
    if (!food) {
      return;
    }

    const centerX = food.x * cellWidth + cellWidth / 2;
    const centerY = food.y * cellHeight + cellHeight / 2;
    const radius = Math.min(cellWidth, cellHeight) * 0.35;

    context.save();
    context.fillStyle = palette.food;
    context.beginPath();
    context.arc(centerX, centerY, radius, 0, Math.PI * 2);
    context.fill();
    context.restore();
  }

  return { render };
}
