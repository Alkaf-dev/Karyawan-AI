import type { OfficeTile } from "@/lib/office-types";

export type GridPoint = { x: number; y: number };

const DIRECTIONS = [
  { x: 1, y: 0 },
  { x: -1, y: 0 },
  { x: 0, y: 1 },
  { x: 0, y: -1 },
];

function key(x: number, y: number) {
  return `${x},${y}`;
}

function nearestWalkable(walkable: Set<string>, point: GridPoint, radius = 4): GridPoint | null {
  if (walkable.has(key(point.x, point.y))) return point;
  for (let r = 1; r <= radius; r += 1) {
    for (let dx = -r; dx <= r; dx += 1) {
      for (let dy = -r; dy <= r; dy += 1) {
        if (Math.abs(dx) !== r && Math.abs(dy) !== r) continue;
        const x = point.x + dx;
        const y = point.y + dy;
        if (walkable.has(key(x, y))) return { x, y };
      }
    }
  }
  return null;
}

export function findOfficePath(
  tiles: OfficeTile[],
  start: GridPoint,
  goal: GridPoint,
): GridPoint[] {
  const walkable = new Set(
    tiles.filter((tile) => tile.is_walkable).map((tile) => key(tile.x, tile.y)),
  );
  const from = nearestWalkable(walkable, { x: Math.round(start.x), y: Math.round(start.y) });
  const to = nearestWalkable(walkable, { x: Math.round(goal.x), y: Math.round(goal.y) });
  if (!from || !to) return [];
  if (from.x === to.x && from.y === to.y) return [to];

  const open: { point: GridPoint; score: number }[] = [
    { point: from, score: Math.abs(to.x - from.x) + Math.abs(to.y - from.y) },
  ];
  const cameFrom = new Map<string, GridPoint>();
  const cost = new Map<string, number>([[key(from.x, from.y), 0]]);
  const closed = new Set<string>();
  let expansions = 0;

  while (open.length > 0 && expansions < 12_000) {
    open.sort((a, b) => a.score - b.score);
    const current = open.shift()!.point;
    const currentKey = key(current.x, current.y);
    if (closed.has(currentKey)) continue;
    closed.add(currentKey);
    expansions += 1;

    if (current.x === to.x && current.y === to.y) {
      const path: GridPoint[] = [current];
      let cursor = current;
      while (true) {
        const previous = cameFrom.get(key(cursor.x, cursor.y));
        if (!previous) break;
        path.push(previous);
        cursor = previous;
      }
      return path.reverse().slice(1);
    }

    const baseCost = cost.get(currentKey) ?? 0;
    for (const direction of DIRECTIONS) {
      const next = { x: current.x + direction.x, y: current.y + direction.y };
      const nextKey = key(next.x, next.y);
      if (!walkable.has(nextKey) || closed.has(nextKey)) continue;
      const nextCost = baseCost + 1;
      if (nextCost >= (cost.get(nextKey) ?? Number.POSITIVE_INFINITY)) continue;
      cameFrom.set(nextKey, current);
      cost.set(nextKey, nextCost);
      open.push({
        point: next,
        score: nextCost + Math.abs(to.x - next.x) + Math.abs(to.y - next.y),
      });
    }
  }
  return [];
}
