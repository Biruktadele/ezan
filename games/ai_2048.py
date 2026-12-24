"""
AI Engine for 2048 Solver
High-performance Expectimax search algorithm with snake heuristic,
smoothness penalty, empty space maximization, and corner anchoring.
"""

import math
import random
from typing import List, Tuple, Dict, Optional

UP, DOWN, LEFT, RIGHT = 0, 1, 2, 3
DIR_NAMES = {UP: "UP", DOWN: "DOWN", LEFT: "LEFT", RIGHT: "RIGHT"}
DIR_ARROWS = {UP: "⬆️", DOWN: "⬇️", LEFT: "⬅️", RIGHT: "➡️"}

WEIGHT_MATRICES = [
    # Top-Left corner snake
    [
        [65536, 32768, 16384, 8192],
        [512,   1024,  2048,  4096],
        [256,   128,   64,    32],
        [2,     4,     8,     16]
    ],
    # Top-Right corner snake
    [
        [8192,  16384, 32768, 65536],
        [4096,  2048,  1024,  512],
        [32,    64,    128,   256],
        [16,    8,     4,     2]
    ]
]


def move_left(grid: List[List[int]]) -> Tuple[List[List[int]], int, bool]:
    """Slide and merge rows to the left."""
    new_grid = []
    total_score = 0
    moved = False
    for r in range(4):
        row = [x for x in grid[r] if x != 0]
        merged = []
        skip = False
        for i in range(len(row)):
            if skip:
                skip = False
                continue
            if i + 1 < len(row) and row[i] == row[i + 1]:
                merged.append(row[i] * 2)
                total_score += row[i] * 2
                skip = True
            else:
                merged.append(row[i])
        merged.extend([0] * (4 - len(merged)))
        if merged != grid[r]:
            moved = True
        new_grid.append(merged)
    return new_grid, total_score, moved


def rotate(grid: List[List[int]]) -> List[List[int]]:
    """Rotate grid 90 degrees clockwise."""
    return [[grid[c][r] for c in range(3, -1, -1)] for r in range(4)]


def move_board(grid: List[List[int]], direction: int) -> Tuple[List[List[int]], int, bool]:
    """Execute move in any direction (0=UP, 1=DOWN, 2=LEFT, 3=RIGHT)."""
    rotations = {LEFT: 0, UP: 3, RIGHT: 2, DOWN: 1}[direction]
    g = grid
    for _ in range(rotations):
        g = rotate(g)
    g, score, moved = move_left(g)
    for _ in range((4 - rotations) % 4):
        g = rotate(g)
    return g, score, moved


def evaluate_board(grid: List[List[int]]) -> float:
    """Heuristic evaluation prioritizing corner anchoring, snake monotonic order, and open cells."""
    empty = sum(row.count(0) for row in grid)
    if empty == 0 and not any(move_board(grid, d)[2] for d in (UP, DOWN, LEFT, RIGHT)):
        return -1e12

    # Smoothness penalty (penalize large differences between adjacent tiles)
    smoothness = 0
    for r in range(4):
        for c in range(4):
            val = grid[r][c]
            if val != 0:
                l_val = math.log2(val)
                if c + 1 < 4 and grid[r][c + 1] != 0:
                    smoothness -= abs(l_val - math.log2(grid[r][c + 1]))
                if r + 1 < 4 and grid[r + 1][c] != 0:
                    smoothness -= abs(l_val - math.log2(grid[r + 1][c]))

    # Matrix snake alignment score
    matrix_scores = []
    for m in WEIGHT_MATRICES:
        s = sum(grid[r][c] * m[r][c] for r in range(4) for c in range(4))
        matrix_scores.append(s)

    return max(matrix_scores) + (empty * 100000) + (smoothness * 10000)


def expectimax(grid: List[List[int]], depth: int, is_player: bool) -> float:
    """Recursive Expectimax search tree with chance-node pruning."""
    if depth == 0:
        return evaluate_board(grid)

    if is_player:
        best_val = -1e15
        has_moves = False
        for d in (UP, LEFT, RIGHT, DOWN):
            new_g, _, moved = move_board(grid, d)
            if moved:
                has_moves = True
                val = expectimax(new_g, depth - 1, False)
                if val > best_val:
                    best_val = val
        return best_val if has_moves else -1e12
    else:
        empty = [(r, c) for r in range(4) for c in range(4) if grid[r][c] == 0]
        if not empty:
            return evaluate_board(grid)

        # Fast sampling for high-branching chance nodes
        if len(empty) > 3:
            empty = empty[:3]

        total_val = 0.0
        for r, c in empty:
            grid[r][c] = 2
            v2 = expectimax(grid, depth - 1, True)
            grid[r][c] = 4
            v4 = expectimax(grid, depth - 1, True)
            grid[r][c] = 0
            total_val += (0.9 * v2 + 0.1 * v4)
        return total_val / len(empty)


class Solver2048:
    """High-level AI Solver interface for 2048."""

    def __init__(self, depth: int = 2):
        self.depth = depth

    def get_best_move(self, grid: List[List[int]]) -> Tuple[Optional[int], Dict[str, Optional[float]]]:
        """
        Evaluate all 4 candidate directions and return the best move
        along with normalized confidence scores for the tactical HUD.
        """
        raw_scores = {}
        best_move = None
        best_score = -1e15

        for d in (UP, LEFT, RIGHT, DOWN):
            new_g, _, moved = move_board(grid, d)
            if moved:
                score = expectimax(new_g, self.depth, False)
                raw_scores[DIR_NAMES[d]] = score
                if score > best_score:
                    best_score = score
                    best_move = d
            else:
                raw_scores[DIR_NAMES[d]] = None

        # Calculate tactical confidence percentages
        valid_scores = [v for v in raw_scores.values() if v is not None]
        confidence: Dict[str, Optional[float]] = {}
        if valid_scores:
            min_s = min(valid_scores)
            shifted = {k: (v - min_s if v is not None else 0.0) for k, v in raw_scores.items()}
            sum_shifted = sum(shifted.values())
            for k in DIR_NAMES.values():
                if raw_scores[k] is None:
                    confidence[k] = None
                elif sum_shifted == 0:
                    confidence[k] = 100.0 / len(valid_scores)
                else:
                    confidence[k] = round((shifted[k] / sum_shifted) * 100.0, 1)
        else:
            confidence = {k: None for k in DIR_NAMES.values()}

        return best_move, confidence

    def get_tactical_phase(self, grid: List[List[int]]) -> str:
        """Determine human-readable AI tactical description."""
        max_val = max(max(row) for row in grid)
        empty = sum(row.count(0) for row in grid)

        if empty <= 2:
            return "TACTICAL RECOVERY: Dense grid evacuation"
        if max_val in (grid[0][0], grid[0][3]):
            return f"CORNER ANCHOR LOCKED: Primary tile {max_val} secured"
        if max_val >= 1024:
            return f"TERMINAL CONSOLIDATION: Pushing for 2048 synthesis"
        if max_val >= 256:
            return f"MONOTONIC LADDER: Organizing descending row hierarchy"
        return "FOUNDATION: Building initial tile cluster"
