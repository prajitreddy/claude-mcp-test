# Progress Log

Tracking problems solved, patterns practiced, weak spots, and spaced-repetition reviews.

| Date | Problem | Pattern(s) | How it went | Revisit by |
|------|---------|-----------|-------------|-----------|
| 2026-05-28 | #102 Binary Tree Level Order Traversal | BFS (queue, level-size trick) | Solid. Needed refreshers on how `deque`/`popleft` (FIFO) work and on the TreeNode object shape (`node.val` vs `node.left`). Independently fixed the "store nodes not values" bug after a guiding question. Wrote the inner loop themselves. | 2026-06-04 |

## Weak spots to revisit
- `deque` mechanics: `append` (back) vs `popleft` (front) = FIFO. Solid now after a walkthrough; recall-check next BFS problem.
- TreeNode structure: `node.left` is a child *node*, `node.left.val` is its number. Watch for confusing the two.
- The "store the node object in the queue, not its value" trap — got it right after a nudge; confirm it's automatic next time.

## Review queue (spaced repetition)
- **2026-06-04** — Re-solve #102 from scratch (no skeleton). Then try a variation cold: #104 Max Depth or #199 Right Side View (same BFS skeleton).
