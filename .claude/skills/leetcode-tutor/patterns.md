# Pattern Library

A growing catalog of the patterns we cover. Each entry: when to reach for it (the
"trigger"), a Python template, complexity, and the problems where we used it.

## BFS (Breadth-First Search) — tree/graph level traversal
- **Trigger / when to use:** "level by level", "level order", shortest path / fewest
  steps, "closest", or anything where *distance from the start* matters. "Level order"
  in the prompt is a dead giveaway for BFS.
- **Idea:** Explore outward in rings using a FIFO queue. Add the start node; repeatedly
  pop from the front and push its neighbors/children to the back. FIFO ordering means you
  finish a whole level before reaching the next.
- **The level-grouping trick:** snapshot `level_size = len(q)` at the top of each `while`
  iteration — that count is exactly the size of the current level, fencing it from the next.
- **Template:**
  ```python
  from collections import deque

  def level_order(root):
      result = []
      if not root:
          return result
      q = deque([root])
      while q:
          level_size = len(q)          # nodes on THIS level
          level = []
          for _ in range(level_size):
              node = q.popleft()       # FIFO: front
              level.append(node.val)
              if node.left:  q.append(node.left)   # store NODES, not values
              if node.right: q.append(node.right)
          result.append(level)
      return result
  ```
- **Complexity:** time O(n) (each node enqueued/dequeued once), space O(n)
  (queue holds at most one level ≈ n/2; result holds all n values).
- **Problems:** #102 Binary Tree Level Order Traversal.
- **Variations (same skeleton):** #103 zigzag (reverse alternate levels), #637 level
  averages (`sum(level)/len(level)`), #199 right-side view (last node per level),
  #104 max depth (count the `while` iterations).
- **Gotchas:**
  1. Store child **nodes** in the queue, not `node.val` — you need each node's own
     children later. (#1 beginner trap.)
  2. Use `deque` + `popleft()` (O(1)), not `list.pop(0)` (O(n)).
  3. Handle `root is None` up front; only enqueue children that exist.

<!--
Template for a new entry:

## <Pattern name>
- **Trigger / when to use:** <what in the problem signals this pattern>
- **Idea:** <one or two sentences>
- **Template:**
  ```python
  # minimal reusable shape
  ```
- **Complexity:** time O(?), space O(?)
- **Problems:** <list>
- **Gotchas:** <common mistakes>
-->
