/**
 * JARVIS 2048 Tactical Game Engine & WebSocket Bridge
 */

class Game2048 {
  constructor() {
    this.board = [
      [0, 0, 0, 0],
      [0, 0, 0, 0],
      [0, 0, 0, 0],
      [0, 0, 0, 0]
    ];
    this.score = 0;
    this.bestScore = parseInt(localStorage.getItem('jarvis_2048_best') || '0', 10);
    this.moves = 0;
    this.maxTile = 2;
    this.isAutoSolving = false;
    this.autoTimer = null;
    this.autoSpeed = 180; // ms
    this.hasWon = false;
    this.continuePlaying = false;
    this.isVoiceEnabled = true;

    this.tilesLayer = document.getElementById('tiles-layer');
    this.scoreVal = document.getElementById('score-val');
    this.bestVal = document.getElementById('best-val');
    this.maxTileVal = document.getElementById('max-tile-val');
    this.movesVal = document.getElementById('moves-val');
    this.strategyPhase = document.getElementById('strategy-phase');
    this.voiceTranscript = document.getElementById('voice-transcript');

    this.confBars = {
      UP: { fill: document.getElementById('fill-up'), val: document.getElementById('val-up') },
      DOWN: { fill: document.getElementById('fill-down'), val: document.getElementById('val-down') },
      LEFT: { fill: document.getElementById('fill-left'), val: document.getElementById('val-left') },
      RIGHT: { fill: document.getElementById('fill-right'), val: document.getElementById('val-right') }
    };

    this.btnAuto = document.getElementById('btn-auto');
    this.btnPause = document.getElementById('btn-pause');
    this.btnHint = document.getElementById('btn-hint');
    this.btnReset = document.getElementById('btn-reset');
    this.btnVoice = document.getElementById('btn-voice-toggle');
    this.speedSlider = document.getElementById('speed-slider');
    this.speedLabel = document.getElementById('speed-label');
    this.gameOverlay = document.getElementById('game-overlay');
    this.overlayTitle = document.getElementById('overlay-title');
    this.overlayMsg = document.getElementById('overlay-msg');
    this.btnContinue = document.getElementById('btn-continue');
    this.btnRestartOverlay = document.getElementById('btn-restart-overlay');

    this.ws = null;
    this.initWebSocket();
    this.bindEvents();
    this.restartGame();
  }

  initWebSocket() {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${proto}//${window.location.host}/ws`;
    
    this.ws = new WebSocket(wsUrl);

    this.ws.onopen = () => {
      console.log('[+] Connected to JARVIS 2048 Brain Bridge.');
      this.requestAiEvaluation();
    };

    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        this.handleAiResponse(data);
      } catch (e) {
        console.error('Error parsing WS message:', e);
      }
    };

    this.ws.onclose = () => {
      console.log('[-] WS disconnected. Reconnecting in 2s...');
      setTimeout(() => this.initWebSocket(), 2000);
    };
  }

  bindEvents() {
    window.addEventListener('keydown', (e) => {
      if (this.isAutoSolving) return;

      const keyMap = {
        ArrowUp: 0, KeyW: 0,
        ArrowDown: 1, KeyS: 1,
        ArrowLeft: 2, KeyA: 2,
        ArrowRight: 3, KeyD: 3
      };

      if (e.code in keyMap) {
        e.preventDefault();
        this.handleMove(keyMap[e.code]);
      }
    });

    this.btnAuto.addEventListener('click', () => this.startAutoSolver());
    this.btnPause.addEventListener('click', () => this.pauseAutoSolver());
    this.btnHint.addEventListener('click', () => this.requestHint());
    this.btnReset.addEventListener('click', () => this.restartGame());
    this.btnVoice.addEventListener('click', () => this.toggleVoice());

    this.speedSlider.addEventListener('input', (e) => {
      this.autoSpeed = parseInt(e.target.value, 10);
      this.speedLabel.textContent = `${this.autoSpeed}ms`;
      if (this.isAutoSolving) {
        this.pauseAutoSolver();
        this.startAutoSolver();
      }
    });

    this.btnContinue.addEventListener('click', () => {
      this.continuePlaying = true;
      this.gameOverlay.style.display = 'none';
      if (this.isAutoSolving) this.startAutoSolver();
    });

    this.btnRestartOverlay.addEventListener('click', () => {
      this.gameOverlay.style.display = 'none';
      this.restartGame();
    });
  }

  restartGame() {
    this.pauseAutoSolver();
    this.board = [
      [0, 0, 0, 0],
      [0, 0, 0, 0],
      [0, 0, 0, 0],
      [0, 0, 0, 0]
    ];
    this.score = 0;
    this.moves = 0;
    this.maxTile = 2;
    this.hasWon = false;
    this.continuePlaying = false;
    this.gameOverlay.style.display = 'none';

    this.spawnRandomTile();
    this.spawnRandomTile();
    this.render();
    this.requestAiEvaluation();

    this.sendServerCommand('reset');
  }

  spawnRandomTile() {
    const emptyCells = [];
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        if (this.board[r][c] === 0) emptyCells.push({ r, c });
      }
    }
    if (emptyCells.length > 0) {
      const choice = emptyCells[Math.floor(Math.random() * emptyCells.length)];
      this.board[choice.r][choice.c] = Math.random() < 0.9 ? 2 : 4;
    }
  }

  handleMove(direction) {
    const prevBoard = JSON.stringify(this.board);
    const { newBoard, scoreEarned, moved } = this.simulateMove(this.board, direction);

    if (moved) {
      this.board = newBoard;
      this.score += scoreEarned;
      this.moves++;

      if (this.score > this.bestScore) {
        this.bestScore = this.score;
        localStorage.setItem('jarvis_2048_best', this.bestScore.toString());
      }

      this.spawnRandomTile();
      this.updateMaxTile();
      this.render();

      // Check 2048 milestone
      if (!this.hasWon && !this.continuePlaying && this.maxTile >= 2048) {
        this.hasWon = true;
        this.pauseAutoSolver();
        this.showOverlay('OBJECTIVE ACHIEVED: 2048', 'Tile 2048 synthesized, Master Biruk!');
        this.sendVoiceBanter('Milestone 2048 unlocked, sir!');
        return;
      }

      // Check Game Over
      if (this.isGameOver()) {
        this.pauseAutoSolver();
        this.showOverlay('TACTICAL GRID EXHAUSTED', `Final Score: ${this.score} • Max Tile: ${this.maxTile}`);
        this.sendVoiceBanter('Grid exhausted, Master Biruk. Ready for reset.');
        return;
      }

      this.requestAiEvaluation();
    }
  }

  updateMaxTile() {
    let max = 2;
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        if (this.board[r][c] > max) max = this.board[r][c];
      }
    }
    this.maxTile = max;
  }

  isGameOver() {
    for (let d = 0; d < 4; d++) {
      const { moved } = this.simulateMove(this.board, d);
      if (moved) return false;
    }
    return true;
  }

  simulateMove(grid, direction) {
    // 0=UP, 1=DOWN, 2=LEFT, 3=RIGHT
    let g = JSON.parse(JSON.stringify(grid));
    const rotations = { 2: 0, 0: 3, 3: 2, 1: 1 }[direction];

    for (let i = 0; i < rotations; i++) g = this.rotateGrid(g);

    let scoreEarned = 0;
    let moved = false;
    const newGrid = [];

    for (let r = 0; r < 4; r++) {
      const row = g[r].filter(v => v !== 0);
      const merged = [];
      let skip = false;

      for (let i = 0; i < row.length; i++) {
        if (skip) {
          skip = false;
          continue;
        }
        if (i + 1 < row.length && row[i] === row[i + 1]) {
          merged.push(row[i] * 2);
          scoreEarned += row[i] * 2;
          skip = true;
        } else {
          merged.push(row[i]);
        }
      }

      while (merged.length < 4) merged.push(0);

      for (let c = 0; c < 4; c++) {
        if (merged[c] !== g[r][c]) moved = true;
      }
      newGrid.push(merged);
    }

    g = newGrid;
    for (let i = 0; i < (4 - rotations) % 4; i++) g = this.rotateGrid(g);

    return { newBoard: g, scoreEarned, moved };
  }

  rotateGrid(grid) {
    const rotated = [];
    for (let c = 0; c < 4; c++) {
      const col = [];
      for (let r = 3; r >= 0; r--) col.push(grid[r][c]);
      rotated.push(col);
    }
    return rotated;
  }

  startAutoSolver() {
    if (this.isGameOver()) return;
    this.isAutoSolving = true;
    this.btnAuto.disabled = true;
    this.btnPause.disabled = false;
    this.btnAuto.classList.add('active');

    this.runAutoStep();
  }

  pauseAutoSolver() {
    this.isAutoSolving = false;
    if (this.autoTimer) {
      clearTimeout(this.autoTimer);
      this.autoTimer = null;
    }
    this.btnAuto.disabled = false;
    this.btnPause.disabled = true;
    this.btnAuto.classList.remove('active');
  }

  runAutoStep() {
    if (!this.isAutoSolving) return;

    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        type: 'step',
        board: this.board,
        score: this.score,
        maxTile: this.maxTile
      }));
    }
  }

  requestAiEvaluation() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        type: 'evaluate',
        board: this.board,
        score: this.score,
        maxTile: this.maxTile
      }));
    }
  }

  requestHint() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        type: 'hint',
        board: this.board,
        score: this.score,
        maxTile: this.maxTile
      }));
    }
  }

  sendVoiceBanter(phrase) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN && this.isVoiceEnabled) {
      this.ws.send(JSON.stringify({
        type: 'speak',
        phrase: phrase
      }));
    }
  }

  sendServerCommand(cmd) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: cmd }));
    }
  }

  toggleVoice() {
    this.isVoiceEnabled = !this.isVoiceEnabled;
    if (this.isVoiceEnabled) {
      this.btnVoice.textContent = '🔊 VOCAL BANTER: ON';
      this.btnVoice.classList.remove('btn-danger');
      this.btnVoice.classList.add('btn-toggle');
    } else {
      this.btnVoice.textContent = '🔇 VOCAL BANTER: MUTED';
      this.btnVoice.classList.remove('btn-toggle');
      this.btnVoice.classList.add('btn-danger');
    }
    this.sendServerCommand(this.isVoiceEnabled ? 'voice_on' : 'voice_off');
  }

  handleAiResponse(data) {
    if (data.strategy) {
      this.strategyPhase.textContent = data.strategy.toUpperCase();
    }

    if (data.confidence) {
      for (const [dir, val] of Object.entries(data.confidence)) {
        if (this.confBars[dir]) {
          if (val === null) {
            this.confBars[dir].val.textContent = 'BLOCKED';
            this.confBars[dir].fill.style.width = '0%';
          } else {
            this.confBars[dir].val.textContent = `${val}%`;
            this.confBars[dir].fill.style.width = `${val}%`;
          }
        }
      }
    }

    if (data.voiceText) {
      this.voiceTranscript.textContent = `"${data.voiceText}"`;
    }

    // Auto-step execution
    if (this.isAutoSolving && data.bestMove !== undefined && data.bestMove !== null) {
      this.handleMove(data.bestMove);
      if (this.isAutoSolving && !this.isGameOver()) {
        this.autoTimer = setTimeout(() => this.runAutoStep(), this.autoSpeed);
      }
    }
  }

  showOverlay(title, msg) {
    this.overlayTitle.textContent = title;
    this.overlayMsg.textContent = msg;
    this.gameOverlay.style.display = 'flex';
  }

  render() {
    this.scoreVal.textContent = this.score;
    this.bestVal.textContent = this.bestScore;
    this.maxTileVal.textContent = this.maxTile;
    this.movesVal.textContent = this.moves;

    // Render tiles
    this.tilesLayer.innerHTML = '';
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        const val = this.board[r][c];
        if (val !== 0) {
          const tile = document.createElement('div');
          tile.className = `tile tile-${val} tile-new`;
          tile.textContent = val;
          tile.style.top = `calc(${r * 25}% + 3px)`;
          tile.style.left = `calc(${c * 25}% + 3px)`;
          this.tilesLayer.appendChild(tile);
        }
      }
    }
  }
}

window.addEventListener('DOMContentLoaded', () => {
  window.jarvisGame = new Game2048();
});
