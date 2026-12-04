"use client";

import { useEffect, useRef } from "react";
import { Minus, Plus, RotateCcw } from "lucide-react";
import type * as Pixi from "pixi.js";

import { findOfficePath, type GridPoint } from "@/lib/office-path";
import type { OfficeSnapshot } from "@/lib/office-types";

const TILE_W = 44;
const TILE_H = 22;
const HALF_W = TILE_W / 2;
const HALF_H = TILE_H / 2;

const STATE_COLORS: Record<string, number> = {
  IDLE: 0x94a3b8,
  THINKING: 0xfbbf24,
  WORKING: 0x5eead4,
  RESEARCHING: 0x60a5fa,
  WRITING: 0xa78bfa,
  DESIGNING: 0xf472b6,
  VIDEO_EDITING: 0xfb923c,
  RECORDING: 0xfb923c,
  EDITING: 0x38bdf8,
  COLLABORATING: 0x2dd4bf,
  POSTING: 0x34d399,
  REVIEWING: 0xfacc15,
  DEVELOPING: 0x22d3ee,
  IN_MEETING: 0xc084fc,
  WAITING_APPROVAL: 0xf59e0b,
  ERROR: 0xfb7185,
  PAUSED: 0x64748b,
};

const OBJECT_STYLES: Record<
  string,
  { height: number; top: number; left: number; right: number }
> = {
  desk: { height: 8, top: 0xb08a5a, left: 0x6d5335, right: 0x8d6b42 },
  chair: { height: 6, top: 0x475569, left: 0x1e293b, right: 0x334155 },
  meeting_table: { height: 9, top: 0x9a7348, left: 0x5c4329, right: 0x7b592f },
  couch: { height: 10, top: 0x4b6473, left: 0x283c48, right: 0x3b5260 },
  plant: { height: 18, top: 0x3f9b5f, left: 0x1f5b38, right: 0x2f7a4a },
  server_rack: { height: 26, top: 0x334155, left: 0x0f172a, right: 0x1e293b },
  whiteboard: { height: 20, top: 0xe2e8f0, left: 0x94a3b8, right: 0xcbd5e1 },
  coffee_machine: { height: 15, top: 0x64748b, left: 0x334155, right: 0x475569 },
  bookshelf: { height: 24, top: 0x7c5a3a, left: 0x4a3522, right: 0x654a2e },
  tv: { height: 18, top: 0x1e293b, left: 0x0f172a, right: 0x172033 },
  studio_light: { height: 24, top: 0xfef3c7, left: 0x94a3b8, right: 0xcbd5e1 },
  camera: { height: 12, top: 0x334155, left: 0x111827, right: 0x1f2937 },
  storage: { height: 18, top: 0x56707a, left: 0x31434c, right: 0x415c66 },
  counter: { height: 10, top: 0xb08968, left: 0x6b513c, right: 0x8b6a50 },
};

type Camera = {
  x: number;
  y: number;
  scale: number;
  fit: number;
  userAdjusted: boolean;
};

type EmployeeView = {
  container: Pixi.Container;
  ring: Pixi.Graphics;
  label: Pixi.Text;
  current: GridPoint;
  target: GridPoint;
  path: GridPoint[];
  selected: boolean;
};

type CanvasCallbacks = {
  onSelectEmployee: (id: string | null) => void;
  onSelectRoom: (id: string | null) => void;
  onFloorClick: (x: number, y: number) => void;
};

type Props = CanvasCallbacks & {
  snapshot: OfficeSnapshot;
  selectedEmployeeId: string | null;
  selectedRoomId: string | null;
};

function isoPoint(x: number, y: number) {
  return { x: (x - y) * HALF_W, y: (x + y) * HALF_H };
}

function colorNumber(value: string | undefined, fallback: number) {
  if (!value) return fallback;
  const parsed = Number.parseInt(value.replace("#", ""), 16);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function clearLayer(layer: Pixi.Container) {
  layer.removeChildren().forEach((child) => {
    child.destroy({ children: true });
  });
}

function drawIsoDiamond(
  graphics: Pixi.Graphics,
  x: number,
  y: number,
  color: number,
  alpha = 1,
  outline = 0x0a1114,
  outlineAlpha = 0.28,
) {
  const top = isoPoint(x, y);
  graphics
    .poly([
      top.x,
      top.y,
      top.x + HALF_W,
      top.y + HALF_H,
      top.x,
      top.y + TILE_H,
      top.x - HALF_W,
      top.y + HALF_H,
    ])
    .fill({ color, alpha })
    .stroke({ color: outline, alpha: outlineAlpha, width: 1 });
}

function drawIsoBox(
  graphics: Pixi.Graphics,
  x: number,
  y: number,
  width: number,
  height: number,
  elevation: number,
  topColor: number,
  leftColor: number,
  rightColor: number,
) {
  const a = isoPoint(x, y);
  const b = isoPoint(x + width, y);
  const c = isoPoint(x + width, y + height);
  const d = isoPoint(x, y + height);
  const lift = elevation;
  graphics
    .poly([a.x, a.y - lift, b.x, b.y - lift, c.x, c.y - lift, d.x, d.y - lift])
    .fill({ color: topColor })
    .stroke({ color: 0x081014, alpha: 0.35, width: 1 });
  graphics
    .poly([a.x, a.y - lift, d.x, d.y - lift, d.x, d.y, a.x, a.y])
    .fill({ color: leftColor })
    .stroke({ color: 0x081014, alpha: 0.25, width: 1 });
  graphics
    .poly([b.x, b.y - lift, c.x, c.y - lift, c.x, c.y, b.x, b.y])
    .fill({ color: rightColor })
    .stroke({ color: 0x081014, alpha: 0.25, width: 1 });
}

export function OfficeCanvas({
  snapshot,
  selectedEmployeeId,
  selectedRoomId,
  onSelectEmployee,
  onSelectRoom,
  onFloorClick,
}: Props) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const readyRef = useRef(false);
  const renderStaticRef = useRef<((snapshot: OfficeSnapshot) => void) | null>(null);
  const renderEmployeesRef = useRef<((snapshot: OfficeSnapshot) => void) | null>(null);
  const selectRef = useRef<((employeeId: string | null, roomId: string | null) => void) | null>(
    null,
  );
  const controlsRef = useRef<{
    zoomIn: () => void;
    zoomOut: () => void;
    reset: () => void;
  } | null>(null);
  const latestSnapshotRef = useRef(snapshot);
  const selectedRoomRef = useRef(selectedRoomId);
  const callbacksRef = useRef<CanvasCallbacks>({
    onSelectEmployee,
    onSelectRoom,
    onFloorClick,
  });

  useEffect(() => {
    latestSnapshotRef.current = snapshot;
  }, [snapshot]);

  useEffect(() => {
    selectedRoomRef.current = selectedRoomId;
  }, [selectedRoomId]);

  useEffect(() => {
    callbacksRef.current = { onSelectEmployee, onSelectRoom, onFloorClick };
  }, [onSelectEmployee, onSelectRoom, onFloorClick]);

  useEffect(() => {
    let disposed = false;
    const host = hostRef.current;
    if (!host) return;

    (async () => {
      const PIXI = await import("pixi.js");
      if (disposed) return;

      const app = new PIXI.Application();
      await app.init({
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: Math.min(window.devicePixelRatio || 1, 2),
        resizeTo: host,
        preference: "webgl",
      });
      if (disposed) {
        app.destroy(true, { children: true });
        return;
      }

      host.appendChild(app.canvas);
      app.canvas.setAttribute("aria-label", "AI Business City isometric office");
      app.canvas.style.touchAction = "none";
      app.canvas.style.display = "block";

      const world = new PIXI.Container();
      world.sortableChildren = true;
      const floorLayer = new PIXI.Container();
      const objectLayer = new PIXI.Container();
      const employeeLayer = new PIXI.Container();
      employeeLayer.sortableChildren = true;
      const labelLayer = new PIXI.Container();
      world.addChild(floorLayer, objectLayer, employeeLayer, labelLayer);
      app.stage.addChild(world);

      const camera: Camera = { x: 0, y: 0, scale: 1, fit: 1, userAdjusted: false };
      const bounds = { centerX: 0, centerY: 0, width: 1, height: 1 };
      const views = new Map<string, EmployeeView>();
      let selectedId: string | null = null;
      let lastSnapshot = latestSnapshotRef.current;

      const applyCamera = () => {
        world.scale.set(camera.scale);
        world.position.set(app.screen.width / 2 + camera.x, app.screen.height / 2 + camera.y);
      };

      const measure = (snapshotValue: OfficeSnapshot) => {
        const width = snapshotValue.floor.width;
        const height = snapshotValue.floor.height;
        const minX = -height * HALF_W;
        const maxX = width * HALF_W;
        const maxY = (width + height) * HALF_H;
        bounds.centerX = (minX + maxX) / 2;
        bounds.centerY = maxY / 2;
        bounds.width = Math.max(maxX - minX, 1);
        bounds.height = Math.max(maxY, 1);
        world.pivot.set(bounds.centerX, bounds.centerY);
      };

      const fit = (snapshotValue: OfficeSnapshot, force: boolean) => {
        measure(snapshotValue);
        const padding = 36;
        camera.fit = Math.max(
          0.25,
          Math.min(
            (app.screen.width - padding) / bounds.width,
            (app.screen.height - padding) / bounds.height,
          ),
        );
        if (force || !camera.userAdjusted) {
          camera.scale = camera.fit;
          camera.x = 0;
          camera.y = 0;
          camera.userAdjusted = false;
        }
        applyCamera();
      };

      const updateSelection = () => {
        for (const [id, view] of views) {
          const isSelected = id === selectedId;
          view.selected = isSelected;
          view.ring.alpha = isSelected ? 1 : 0;
          view.container.scale.set(isSelected ? 1.12 : 1);
          view.label.style.fontWeight = isSelected ? "700" : "500";
          view.label.style.fill = isSelected ? 0x99f6e4 : 0xcbd5e1;
        }
      };

      const makeLabel = (text: string, color: number) =>
        new PIXI.Text({
          text,
          style: {
            fontFamily: "Inter, Segoe UI, sans-serif",
            fontSize: 9,
            fill: color,
            fontWeight: "600",
            stroke: { color: 0x081014, width: 3 },
            align: "center",
          },
        });

      const renderStatic = (snapshotValue: OfficeSnapshot) => {
        lastSnapshot = snapshotValue;
        clearLayer(floorLayer);
        clearLayer(objectLayer);
        clearLayer(labelLayer);

        const floorGraphics = new PIXI.Graphics();
        const sortedTiles = snapshotValue.tiles
          .slice()
          .sort((a, b) => a.x + a.y - (b.x + b.y) || a.y - b.y);
        for (const tile of sortedTiles) {
          if (tile.tile_type === "wall") continue;
          drawIsoDiamond(
            floorGraphics,
            tile.x,
            tile.y,
            colorNumber(tile.color, 0x1e2b31),
            tile.is_walkable ? 1 : 0.42,
            0x0b1317,
            tile.tile_type === "door" ? 0.65 : 0.18,
          );
        }
        floorLayer.addChild(floorGraphics);

        for (const room of snapshotValue.rooms) {
          const border = new PIXI.Graphics();
          const corners = [
            isoPoint(room.x, room.y),
            isoPoint(room.x + room.width, room.y),
            isoPoint(room.x + room.width, room.y + room.height),
            isoPoint(room.x, room.y + room.height),
          ];
          const points = corners.flatMap((point) => [point.x, point.y]);
          const selected = room.id === selectedRoomRef.current;
          border
            .poly(points)
            .stroke({
              color: colorNumber(room.color, 0x5eead4),
              alpha: selected ? 0.9 : 0.38,
              width: selected ? 3 : 1.5,
            });
          floorLayer.addChild(border);

          const center = isoPoint(room.x + room.width / 2, room.y + room.height / 2);
          const label = makeLabel(room.name, 0xe2e8f0);
          label.anchor.set(0.5);
          label.alpha = 0.92;
          const plate = new PIXI.Graphics();
          const width = label.width + 14;
          const height = label.height + 8;
          plate
            .roundRect(-width / 2, -height / 2, width, height, 5)
            .fill({ color: 0x071014, alpha: 0.72 })
            .stroke({ color: colorNumber(room.color, 0x5eead4), alpha: 0.35, width: 1 });
          const labelContainer = new PIXI.Container();
          labelContainer.addChild(plate, label);
          labelContainer.position.set(center.x, center.y - 9);
          labelContainer.eventMode = "static";
          labelContainer.cursor = "pointer";
          labelContainer.on("pointertap", (event: Pixi.FederatedPointerEvent) => {
            event.stopPropagation();
            callbacksRef.current.onSelectRoom(room.id);
            callbacksRef.current.onSelectEmployee(null);
          });
          labelContainer.on("pointerover", () => {
            labelContainer.scale.set(1.06);
          });
          labelContainer.on("pointerout", () => {
            labelContainer.scale.set(1);
          });
          labelLayer.addChild(labelContainer);
        }

        const objects = snapshotValue.objects
          .slice()
          .sort((a, b) => a.x + a.y - (b.x + b.y) || a.y - b.y);
        for (const object of objects) {
          const style = OBJECT_STYLES[object.object_type] ?? {
            height: 8,
            top: 0x94a3b8,
            left: 0x475569,
            right: 0x64748b,
          };
          const graphics = new PIXI.Graphics();
          if (object.object_type === "plant") {
            drawIsoBox(
              graphics,
              object.x,
              object.y,
              object.width,
              object.height,
              7,
              0x7c5a3a,
              0x3d2c1c,
              0x5a422a,
            );
            graphics
              .circle(isoPoint(object.x + object.width / 2, object.y + object.height / 2).x, isoPoint(object.x + object.width / 2, object.y + object.height / 2).y - 13, 7)
              .fill({ color: 0x2f7a4a });
            graphics
              .circle(isoPoint(object.x + object.width / 2, object.y + object.height / 2).x - 4, isoPoint(object.x + object.width / 2, object.y + object.height / 2).y - 18, 5)
              .fill({ color: 0x3f9b5f });
          } else {
            drawIsoBox(
              graphics,
              object.x,
              object.y,
              object.width,
              object.height,
              style.height,
              style.top,
              style.left,
              style.right,
            );
            if (object.object_type === "server_rack") {
              const center = isoPoint(object.x + 0.5, object.y + 0.5);
              for (let row = 0; row < 4; row += 1) {
                graphics
                  .rect(center.x - 7, center.y - style.height + 4 + row * 4, 2, 1.5)
                  .fill({ color: 0x5eead4 });
              }
            }
            if (object.object_type === "desk") {
              const center = isoPoint(object.x + object.width / 2, object.y + 0.4);
              graphics
                .rect(center.x - 5, center.y - style.height - 7, 10, 6)
                .fill({ color: 0x0f1a20 })
                .stroke({ color: 0x5eead4, alpha: 0.5, width: 0.7 });
            }
          }
          objectLayer.addChild(graphics);
        }

        for (const station of snapshotValue.workstations) {
          const center = isoPoint(station.x, station.y);
          const graphics = new PIXI.Graphics();
          graphics
            .ellipse(center.x, center.y - 2, 4, 2)
            .fill({ color: 0x2dd4bf, alpha: 0.22 });
          objectLayer.addChild(graphics);
        }

        measure(snapshotValue);
        fit(snapshotValue, false);
        updateSelection();
      };

      const syncEmployees = (snapshotValue: OfficeSnapshot) => {
        lastSnapshot = snapshotValue;
        const employeeIds = new Set(snapshotValue.employees.map((employee) => employee.id));
        for (const [id, view] of views) {
          if (!employeeIds.has(id)) {
            view.container.destroy({ children: true });
            views.delete(id);
          }
        }

        for (const employee of snapshotValue.employees) {
          let view = views.get(employee.id);
          if (!view) {
            const container = new PIXI.Container();
            const appearance = employee.appearance;
            const bodyColor = colorNumber(appearance?.shirt_color, 0x2dd4bf);
            const accentColor = colorNumber(appearance?.accent_color, 0xfbbf24);
            const skinTone = colorNumber(appearance?.skin_tone, 0xd6a37c);
            const hairColor = colorNumber(appearance?.hair_color, 0x3b2a20);

            const ring = new PIXI.Graphics();
            ring
              .ellipse(0, 0, 13, 6)
              .stroke({ color: 0x5eead4, width: 2, alpha: 1 });
            ring.alpha = 0;

            const shadow = new PIXI.Graphics();
            shadow.ellipse(0, 0, 9, 4).fill({ color: 0x020608, alpha: 0.45 });

            const body = new PIXI.Graphics();
            body
              .roundRect(-5, -17, 10, 15, 3)
              .fill({ color: bodyColor })
              .stroke({ color: 0x071014, alpha: 0.55, width: 1 });
            body
              .rect(-1.2, -14, 2.4, 9)
              .fill({ color: accentColor, alpha: 0.9 });

            const head = new PIXI.Graphics();
            head
              .circle(0, -22, 5.2)
              .fill({ color: skinTone })
              .stroke({ color: 0x071014, alpha: 0.4, width: 1 });
            head
              .rect(-5, -27.4, 10, 3.4)
              .fill({ color: hairColor });

            const status = new PIXI.Graphics();
            status.circle(8, -28, 2.6).fill({ color: 0x64748b });

            const label = makeLabel(employee.name.split(" ")[0] || employee.name, 0xcbd5e1);
            label.anchor.set(0.5);
            label.position.set(0, -37);

            container.addChild(ring, shadow, body, head, status, label);
            container.eventMode = "static";
            container.cursor = "pointer";
            container.on("pointertap", (event: Pixi.FederatedPointerEvent) => {
              event.stopPropagation();
              callbacksRef.current.onSelectEmployee(employee.id);
              callbacksRef.current.onSelectRoom(employee.room_id);
            });
            container.on("pointerover", () => {
              if (!view?.selected) container.scale.set(1.06);
            });
            container.on("pointerout", () => {
              if (!view?.selected) container.scale.set(1);
            });

            const position = employee.position;
            const current = { x: position?.x ?? 0, y: position?.y ?? 0 };
            view = {
              container,
              ring,
              label,
              current,
              target: current,
              path: [],
              selected: false,
            };
            views.set(employee.id, view);
            employeeLayer.addChild(container);
          }

          const position = employee.position;
          const targetX = position?.target_x ?? position?.x ?? view.current.x;
          const targetY = position?.target_y ?? position?.y ?? view.current.y;
          if (
            Math.abs(targetX - view.target.x) > 0.01 ||
            Math.abs(targetY - view.target.y) > 0.01
          ) {
            view.target = { x: targetX, y: targetY };
            const path = findOfficePath(snapshotValue.tiles, view.current, view.target);
            view.path = path;
            if (view.path.length === 0) {
              view.path = [view.target];
            } else if (
              Math.abs(view.path[view.path.length - 1].x - targetX) > 0.05 ||
              Math.abs(view.path[view.path.length - 1].y - targetY) > 0.05
            ) {
              view.path.push(view.target);
            }
          } else if (!position?.is_moving) {
            view.current = { x: position?.x ?? view.current.x, y: position?.y ?? view.current.y };
            view.target = view.current;
            view.path = [];
          }

          view.label.text = employee.name.split(" ")[0] || employee.name;
          const dot = view.container.children[4];
          if (dot instanceof PIXI.Graphics) {
            dot.clear();
            dot
              .circle(8, -28, 2.6)
              .fill({ color: STATE_COLORS[employee.state?.state || "IDLE"] ?? 0x64748b });
          }
          view.container.position.set(
            isoPoint(view.current.x, view.current.y).x,
            isoPoint(view.current.x, view.current.y).y,
          );
          view.container.zIndex = view.current.x + view.current.y;
        }
        updateSelection();
      };

      const tick = (ticker: Pixi.Ticker) => {
        const dt = Math.min(ticker.deltaMS / 1000, 0.1);
        for (const view of views.values()) {
          if (view.path.length > 0) {
            let remaining = 3.2 * dt;
            while (remaining > 0 && view.path.length > 0) {
              const next = view.path[0];
              const dx = next.x - view.current.x;
              const dy = next.y - view.current.y;
              const distance = Math.hypot(dx, dy);
              if (distance <= remaining || distance < 0.001) {
                view.current = { x: next.x, y: next.y };
                view.path.shift();
                remaining -= distance;
              } else {
                view.current = {
                  x: view.current.x + (dx / distance) * remaining,
                  y: view.current.y + (dy / distance) * remaining,
                };
                remaining = 0;
              }
            }
          }
          const point = isoPoint(view.current.x, view.current.y);
          view.container.position.set(point.x, point.y);
          view.container.zIndex = view.current.x + view.current.y;
        }
      };
      app.ticker.add(tick);

      renderStaticRef.current = renderStatic;
      renderEmployeesRef.current = syncEmployees;
      selectRef.current = (employeeId) => {
        selectedId = employeeId;
        updateSelection();
      };

      const zoomBy = (factor: number) => {
        const previous = camera.scale;
        camera.scale = Math.max(
          camera.fit * 0.55,
          Math.min(camera.fit * 4.5, camera.scale * factor),
        );
        camera.userAdjusted = true;
        if (previous !== camera.scale) {
          applyCamera();
        }
      };

      controlsRef.current = {
        zoomIn: () => zoomBy(1.18),
        zoomOut: () => zoomBy(1 / 1.18),
        reset: () => fit(lastSnapshot, true),
      };

      const canvas = app.canvas;
      let dragging = false;
      let dragStartX = 0;
      let dragStartY = 0;
      let dragCameraX = 0;
      let dragCameraY = 0;
      let dragDistance = 0;

      const onPointerDown = (event: PointerEvent) => {
        if (event.button !== 0) return;
        dragging = true;
        dragDistance = 0;
        dragStartX = event.clientX;
        dragStartY = event.clientY;
        dragCameraX = camera.x;
        dragCameraY = camera.y;
        canvas.setPointerCapture(event.pointerId);
      };

      const onPointerMove = (event: PointerEvent) => {
        if (!dragging) return;
        const dx = event.clientX - dragStartX;
        const dy = event.clientY - dragStartY;
        dragDistance = Math.max(dragDistance, Math.hypot(dx, dy));
        if (dragDistance > 4) {
          camera.x = dragCameraX + dx;
          camera.y = dragCameraY + dy;
          applyCamera();
        }
      };

      const endDrag = (event: PointerEvent) => {
        if (!dragging) return;
        dragging = false;
        if (canvas.hasPointerCapture(event.pointerId)) {
          canvas.releasePointerCapture(event.pointerId);
        }
      };

      const onWheel = (event: WheelEvent) => {
        event.preventDefault();
        zoomBy(event.deltaY < 0 ? 1.1 : 1 / 1.1);
      };

      const onKeyDown = (event: KeyboardEvent) => {
        const target = event.target as HTMLElement | null;
        if (
          target &&
          (target.tagName === "INPUT" ||
            target.tagName === "TEXTAREA" ||
            target.tagName === "SELECT" ||
            target.isContentEditable)
        ) {
          return;
        }
        const step = 32;
        if (event.key === "Escape") {
          callbacksRef.current.onSelectEmployee(null);
          callbacksRef.current.onSelectRoom(null);
          return;
        }
        if (event.key === "=" || event.key === "+") {
          event.preventDefault();
          zoomBy(1.15);
          return;
        }
        if (event.key === "-" || event.key === "_") {
          event.preventDefault();
          zoomBy(1 / 1.15);
          return;
        }
        const movement: Record<string, { x: number; y: number }> = {
          ArrowLeft: { x: step, y: 0 },
          a: { x: step, y: 0 },
          A: { x: step, y: 0 },
          ArrowRight: { x: -step, y: 0 },
          d: { x: -step, y: 0 },
          D: { x: -step, y: 0 },
          ArrowUp: { x: 0, y: step },
          w: { x: 0, y: step },
          W: { x: 0, y: step },
          ArrowDown: { x: 0, y: -step },
          s: { x: 0, y: -step },
          S: { x: 0, y: -step },
        };
        const delta = movement[event.key];
        if (!delta) return;
        event.preventDefault();
        camera.x += delta.x;
        camera.y += delta.y;
        camera.userAdjusted = true;
        applyCamera();
      };

      const onStageTap = (event: Pixi.FederatedPointerEvent) => {
        if (dragDistance > 5) return;
        const local = world.toLocal(event.global);
        const gx = local.y / TILE_H + local.x / TILE_W;
        const gy = local.y / TILE_H - local.x / TILE_W;
        const x = Math.floor(gx);
        const y = Math.floor(gy);
        if (x < 0 || y < 0 || x >= lastSnapshot.floor.width || y >= lastSnapshot.floor.height) {
          return;
        }
        callbacksRef.current.onFloorClick(x, y);
      };

      app.stage.eventMode = "static";
      app.stage.hitArea = app.screen;
      app.stage.on("pointertap", onStageTap);
      canvas.addEventListener("pointerdown", onPointerDown);
      canvas.addEventListener("pointermove", onPointerMove);
      canvas.addEventListener("pointerup", endDrag);
      canvas.addEventListener("pointercancel", endDrag);
      canvas.addEventListener("wheel", onWheel, { passive: false });
      window.addEventListener("keydown", onKeyDown);

      const observer = new ResizeObserver(() => {
        if (!lastSnapshot) return;
        app.renderer.resize(host.clientWidth, host.clientHeight);
        app.stage.hitArea = app.screen;
        fit(lastSnapshot, !camera.userAdjusted);
      });
      observer.observe(host);

      readyRef.current = true;
      renderStatic(latestSnapshotRef.current);
      fit(latestSnapshotRef.current, true);
      syncEmployees(latestSnapshotRef.current);
      if (selectedEmployeeId) {
        selectRef.current(selectedEmployeeId, selectedRoomId);
      }

      const cleanup = () => {
        readyRef.current = false;
        observer.disconnect();
        window.removeEventListener("keydown", onKeyDown);
        canvas.removeEventListener("pointerdown", onPointerDown);
        canvas.removeEventListener("pointermove", onPointerMove);
        canvas.removeEventListener("pointerup", endDrag);
        canvas.removeEventListener("pointercancel", endDrag);
        canvas.removeEventListener("wheel", onWheel);
        app.ticker.remove(tick);
        app.destroy(true, { children: true });
      };
      (host as HTMLDivElement & { __officeCleanup?: () => void }).__officeCleanup = cleanup;
    })();

    return () => {
      disposed = true;
      const cleanup = (host as HTMLDivElement & { __officeCleanup?: () => void })
        .__officeCleanup;
      cleanup?.();
    };
    // The renderer is created once per mount; data updates flow through refs below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (readyRef.current) renderStaticRef.current?.(snapshot);
    // Rebuild only when structural data changes, not on employee event updates.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    snapshot.building,
    snapshot.floor,
    snapshot.rooms,
    snapshot.tiles,
    snapshot.objects,
    snapshot.workstations,
    selectedRoomId,
  ]);

  useEffect(() => {
    if (readyRef.current) renderEmployeesRef.current?.(latestSnapshotRef.current);
  }, [snapshot.employees]);

  useEffect(() => {
    selectRef.current?.(selectedEmployeeId, selectedRoomId);
  }, [selectedEmployeeId, selectedRoomId]);

  return (
    <div className="relative h-full w-full overflow-hidden">
      <div ref={hostRef} className="h-full w-full" />
      <div className="pointer-events-none absolute inset-x-0 bottom-3 flex items-end justify-between gap-3 px-3">
        <div className="pointer-events-auto flex items-center gap-1.5 rounded-lg border border-white/10 bg-slate-950/80 p-1 backdrop-blur">
          <button
            type="button"
            aria-label="Zoom out"
            onClick={() => controlsRef.current?.zoomOut()}
            className="flex size-7 items-center justify-center rounded text-slate-300 transition hover:bg-white/10 hover:text-white"
          >
            <Minus className="size-3.5" />
          </button>
          <button
            type="button"
            aria-label="Reset view"
            onClick={() => controlsRef.current?.reset()}
            className="flex size-7 items-center justify-center rounded text-slate-300 transition hover:bg-white/10 hover:text-white"
          >
            <RotateCcw className="size-3.5" />
          </button>
          <button
            type="button"
            aria-label="Zoom in"
            onClick={() => controlsRef.current?.zoomIn()}
            className="flex size-7 items-center justify-center rounded text-slate-300 transition hover:bg-white/10 hover:text-white"
          >
            <Plus className="size-3.5" />
          </button>
        </div>
        <div className="pointer-events-none rounded-lg border border-white/8 bg-slate-950/70 px-2.5 py-1.5 text-[10px] leading-relaxed text-slate-400 backdrop-blur">
          Drag to pan · Scroll to zoom · Click a station to dispatch · Esc closes
        </div>
      </div>
    </div>
  );
}
