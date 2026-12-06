"use client";

import { useEffect, useRef } from "react";
import { Minus, Plus, RotateCcw } from "lucide-react";
import type * as Pixi from "pixi.js";

import {
  HALF_H,
  HALF_W,
  STATE_BUBBLES,
  TILE_H,
  TILE_W,
  TYPING_STATES,
  buildObject,
  buildPerson,
  buildRoomWalls,
  buildWorkstation,
  colorNumber,
  drawFloorTile,
  isoPoint,
  paintScreen,
  paintServerLeds,
  personLook,
  type PersonParts,
  type ScreenRef,
  type ServerLed,
} from "@/components/office/office-art";
import { findOfficePath, type GridPoint } from "@/lib/office-path";
import type { OfficeRoom, OfficeSnapshot } from "@/lib/office-types";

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
  REPORTING: 0x2dd4bf,
  ERROR: 0xfb7185,
  PAUSED: 0x64748b,
};

/** Show name tags for everyone once zoomed in this far past the fit-to-screen scale. */
const LABEL_ZOOM = 1.7;

type Camera = {
  x: number;
  y: number;
  scale: number;
  fit: number;
  userAdjusted: boolean;
};

type EmployeeView = {
  container: Pixi.Container;
  person: PersonParts;
  ring: Pixi.Graphics;
  label: Pixi.Container;
  labelText: Pixi.Text;
  bubble: Pixi.Container;
  bubbleText: Pixi.Text;
  current: GridPoint;
  target: GridPoint;
  path: GridPoint[];
  selected: boolean;
  hovered: boolean;
  state: string;
  workstationId: string | null;
  phase: number;
  walkTime: number;
  facingBack: boolean;
  flip: number;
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

function clearLayer(layer: Pixi.Container) {
  layer.removeChildren().forEach((child) => {
    child.destroy({ children: true });
  });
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
      const floorLayer = new PIXI.Container();
      // Everything that stands up (walls, furniture, people) shares one depth-sorted layer.
      const sceneLayer = new PIXI.Container();
      sceneLayer.sortableChildren = true;
      const labelLayer = new PIXI.Container();
      world.addChild(floorLayer, sceneLayer, labelLayer);
      app.stage.addChild(world);

      const camera: Camera = { x: 0, y: 0, scale: 1, fit: 1, userAdjusted: false };
      const bounds = { centerX: 0, centerY: 0, width: 1, height: 1 };
      const views = new Map<string, EmployeeView>();
      const staticScene: Pixi.Container[] = [];
      let screensByStation = new Map<string, ScreenRef[]>();
      let seats = new Map<string, GridPoint>();
      let leds: ServerLed[] = [];
      let selectedId: string | null = null;
      let lastSnapshot = latestSnapshotRef.current;
      let clock = 0;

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
        bounds.centerY = maxY / 2 - 12;
        bounds.width = Math.max(maxX - minX, 1);
        bounds.height = Math.max(maxY + 30, 1);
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

      const labelsVisible = () => camera.scale >= camera.fit * LABEL_ZOOM;

      const updateSelection = () => {
        const showAll = labelsVisible();
        for (const [id, view] of views) {
          const isSelected = id === selectedId;
          view.selected = isSelected;
          view.ring.alpha = isSelected ? 1 : 0;
          view.person.root.scale.set(isSelected ? 1.12 : 1);
          view.labelText.style.fontWeight = isSelected ? "700" : "600";
          view.labelText.style.fill = isSelected ? 0x99f6e4 : 0xf1f5f9;
          view.label.visible = showAll || isSelected || view.hovered;
        }
      };

      const makeLabel = (text: string, color: number, size = 9) =>
        new PIXI.Text({
          text,
          style: {
            fontFamily: "Inter, Segoe UI, sans-serif",
            fontSize: size,
            fill: color,
            fontWeight: "600",
            stroke: { color: 0x081014, width: 3 },
            align: "center",
          },
        });

      const renderStatic = (snapshotValue: OfficeSnapshot) => {
        lastSnapshot = snapshotValue;
        clearLayer(floorLayer);
        clearLayer(labelLayer);
        for (const item of staticScene) item.destroy({ children: true });
        staticScene.length = 0;
        screensByStation = new Map();
        seats = new Map();
        leds = [];

        const rooms = new Map<string, OfficeRoom>(snapshotValue.rooms.map((room) => [room.id, room]));
        const addToScene = (item: Pixi.Container, depth: number) => {
          item.zIndex = depth;
          sceneLayer.addChild(item);
          staticScene.push(item);
        };

        // floors
        const floorGraphics = new PIXI.Graphics();
        const sortedTiles = snapshotValue.tiles
          .slice()
          .sort((a, b) => a.x + a.y - (b.x + b.y) || a.y - b.y);
        for (const tile of sortedTiles) {
          if (tile.tile_type === "wall") continue;
          drawFloorTile(floorGraphics, tile.x, tile.y, tile.tile_type, tile.room_id ? rooms.get(tile.room_id) : undefined);
        }
        floorLayer.addChild(floorGraphics);

        // selection outline for the chosen room
        const selectedRoom = snapshotValue.rooms.find((room) => room.id === selectedRoomRef.current);
        if (selectedRoom) {
          const outline = new PIXI.Graphics();
          const corners = [
            isoPoint(selectedRoom.x, selectedRoom.y),
            isoPoint(selectedRoom.x + selectedRoom.width, selectedRoom.y),
            isoPoint(selectedRoom.x + selectedRoom.width, selectedRoom.y + selectedRoom.height),
            isoPoint(selectedRoom.x, selectedRoom.y + selectedRoom.height),
          ];
          outline
            .poly(corners.flatMap((point) => [point.x, point.y]))
            .fill({ color: colorNumber(selectedRoom.color, 0x5eead4), alpha: 0.12 })
            .stroke({ color: colorNumber(selectedRoom.color, 0x5eead4), alpha: 0.9, width: 2.5 });
          floorLayer.addChild(outline);
        }

        // walls with door gaps
        const doors = new Set(
          snapshotValue.tiles.filter((tile) => tile.tile_type === "door").map((tile) => `${tile.x},${tile.y}`),
        );
        for (const room of snapshotValue.rooms) {
          for (const segment of buildRoomWalls(PIXI, room, doors)) {
            addToScene(segment.graphics, segment.depth);
          }

          // room name plate hanging in the corridor in front of the room
          const anchor = isoPoint(room.x + room.width, room.y + room.height);
          const label = makeLabel(room.name, 0xf8fafc, 9);
          label.anchor.set(0.5);
          const plate = new PIXI.Graphics();
          const width = label.width + 16;
          const height = label.height + 8;
          plate
            .roundRect(-width / 2, -height / 2, width, height, 6)
            .fill({ color: 0x0b1418, alpha: 0.82 })
            .stroke({ color: colorNumber(room.color, 0x5eead4), alpha: 0.7, width: 1.2 });
          const labelContainer = new PIXI.Container();
          labelContainer.addChild(plate, label);
          labelContainer.position.set(anchor.x, anchor.y + 4);
          labelContainer.eventMode = "static";
          labelContainer.cursor = "pointer";
          labelContainer.on("pointertap", (event: Pixi.FederatedPointerEvent) => {
            event.stopPropagation();
            callbacksRef.current.onSelectRoom(room.id);
            callbacksRef.current.onSelectEmployee(null);
          });
          labelContainer.on("pointerover", () => labelContainer.scale.set(1.08));
          labelContainer.on("pointerout", () => labelContainer.scale.set(1));
          labelLayer.addChild(labelContainer);
        }

        // Work desks fill department rooms; in shared spaces (lobby, lounge, meeting, server
        // room) only desks somebody actually sits at are shown. Room equipment wins a tile
        // unless a person is assigned to the desk there.
        const assigned = new Set(
          snapshotValue.employees.map((employee) => employee.workstation_id).filter(Boolean) as string[],
        );
        const deskZones = new Set(["department", "office", "studio"]);
        const objectTiles = new Map<string, string>();
        for (const object of snapshotValue.objects) {
          for (let dx = 0; dx < object.width; dx += 1) {
            for (let dy = 0; dy < object.height; dy += 1) {
              objectTiles.set(`${object.x + dx},${object.y + dy}`, object.id);
            }
          }
        }
        const stations = snapshotValue.workstations.filter((station) => {
          if (assigned.has(station.id)) return true;
          const room = rooms.get(station.room_id);
          if (!room || !deskZones.has(room.zone_type)) return false;
          return !objectTiles.has(`${station.x},${station.y}`);
        });
        const displacedObjects = new Set(
          stations
            .filter((station) => assigned.has(station.id))
            .map((station) => objectTiles.get(`${station.x},${station.y}`))
            .filter(Boolean) as string[],
        );

        // furniture and room equipment
        for (const object of snapshotValue.objects) {
          if (displacedObjects.has(object.id) && object.width * object.height === 1) continue;
          const art = buildObject(PIXI, object, object.room_id ? rooms.get(object.room_id) : undefined, leds);
          addToScene(art.container, art.depth);
        }

        // cubicles: desk + computer + chair for every workstation in use
        for (const station of stations) {
          const art = buildWorkstation(PIXI, station, rooms.get(station.room_id));
          addToScene(art.desk, art.depth);
          addToScene(art.chairBack, art.seat.x + art.seat.y + 0.05);
          screensByStation.set(station.id, art.screens);
          seats.set(station.id, art.seat);
        }

        measure(snapshotValue);
        fit(snapshotValue, false);
        paintScreens();
        for (const led of leds) paintServerLeds(led, clock);
        updateSelection();
      };

      const isSeated = (view: EmployeeView) => {
        if (!view.workstationId || view.path.length > 0) return false;
        const seat = seats.get(view.workstationId);
        if (!seat) return false;
        return Math.abs(seat.x - view.current.x) < 0.35 && Math.abs(seat.y - view.current.y) < 0.35;
      };

      const paintScreens = () => {
        const busy = new Map<string, number>();
        for (const view of views.values()) {
          if (view.workstationId && isSeated(view) && view.state !== "IDLE" && view.state !== "PAUSED") {
            busy.set(view.workstationId, STATE_COLORS[view.state] ?? 0x5eead4);
          } else if (view.workstationId && isSeated(view)) {
            busy.set(view.workstationId, 0x7dd3fc);
          }
        }
        for (const [stationId, screens] of screensByStation) {
          const color = busy.get(stationId) ?? null;
          for (const screen of screens) paintScreen(screen, color, clock + screen.x);
        }
      };

      const syncEmployees = (snapshotValue: OfficeSnapshot) => {
        lastSnapshot = snapshotValue;
        const employeeIds = new Set(snapshotValue.employees.map((employee) => employee.id));
        for (const [id, view] of views) {
          if (!employeeIds.has(id)) {
            view.container.destroy({ children: true });
            view.label.destroy({ children: true });
            views.delete(id);
          }
        }

        for (const employee of snapshotValue.employees) {
          let view = views.get(employee.id);
          if (!view) {
            const container = new PIXI.Container();
            const person = buildPerson(PIXI, personLook(employee.appearance, employee.id));

            const ring = new PIXI.Graphics();
            ring.ellipse(0, 0, 12, 5.5).stroke({ color: 0x5eead4, width: 2, alpha: 1 });
            ring.alpha = 0;

            const bubble = new PIXI.Container();
            const bubbleBg = new PIXI.Graphics();
            bubbleBg
              .roundRect(-7.5, -7.5, 15, 13, 5)
              .fill({ color: 0xffffff, alpha: 0.95 })
              .stroke({ color: 0x0f172a, alpha: 0.25, width: 0.8 });
            bubbleBg.poly([-2, 5.4, 2, 5.4, 0, 8.5]).fill({ color: 0xffffff, alpha: 0.95 });
            const bubbleText = new PIXI.Text({ text: "", style: { fontSize: 9, align: "center" } });
            bubbleText.anchor.set(0.5);
            bubbleText.position.set(0, -1);
            bubble.addChild(bubbleBg, bubbleText);
            bubble.position.set(0, -40);
            bubble.visible = false;

            container.addChild(ring, person.root, bubble);
            container.eventMode = "static";
            container.cursor = "pointer";
            container.hitArea = new PIXI.Rectangle(-9, -34, 18, 36);

            const labelText = makeLabel(employee.name.split(" ")[0] || employee.name, 0xf1f5f9, 8);
            labelText.anchor.set(0.5);
            const label = new PIXI.Container();
            label.addChild(labelText);
            label.visible = false;
            labelLayer.addChild(label);

            const position = employee.position;
            const current = { x: position?.x ?? 0, y: position?.y ?? 0 };
            const created: EmployeeView = {
              container,
              person,
              ring,
              label,
              labelText,
              bubble,
              bubbleText,
              current,
              target: current,
              path: [],
              selected: false,
              hovered: false,
              state: "IDLE",
              workstationId: employee.workstation_id,
              phase: Math.random() * Math.PI * 2,
              walkTime: 0,
              facingBack: false,
              flip: 1,
            };
            container.on("pointertap", (event: Pixi.FederatedPointerEvent) => {
              event.stopPropagation();
              callbacksRef.current.onSelectEmployee(employee.id);
              callbacksRef.current.onSelectRoom(employee.room_id);
            });
            container.on("pointerover", () => {
              created.hovered = true;
              updateSelection();
            });
            container.on("pointerout", () => {
              created.hovered = false;
              updateSelection();
            });
            view = created;
            views.set(employee.id, view);
            sceneLayer.addChild(container);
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

          view.workstationId = employee.workstation_id;
          view.state = employee.state?.state || "IDLE";
          view.labelText.text = employee.name.split(" ")[0] || employee.name;
          const emoji = STATE_BUBBLES[view.state];
          view.bubble.visible = Boolean(emoji);
          view.bubbleText.text = emoji ?? "";
        }
        paintScreens();
        updateSelection();
      };

      const placeView = (view: EmployeeView) => {
        const point = isoPoint(view.current.x, view.current.y);
        view.container.position.set(point.x, point.y);
        view.container.zIndex = view.current.x + view.current.y;
        view.label.position.set(point.x, point.y + (isSeated(view) ? -36 : -38));
      };

      const animatePerson = (view: EmployeeView, dt: number, moving: boolean, dx: number, dy: number) => {
        const p = view.person;
        const seated = isSeated(view);
        p.standing.visible = !seated;
        p.seated.visible = seated;
        const t = clock + view.phase;
        if (seated) {
          const typing = TYPING_STATES.has(view.state);
          const thinking = view.state === "THINKING" || view.state === "WAITING_APPROVAL";
          p.seatedTorso.y = Math.sin(t * 1.6) * 0.35;
          p.seatedArmL.y = typing ? Math.max(0, Math.sin(t * 14)) * -1.4 : 0;
          p.seatedArmR.y = typing ? Math.max(0, Math.sin(t * 14 + 1.7)) * -1.4 : 0;
          p.seatedTorso.rotation = thinking ? Math.sin(t * 0.8) * 0.06 : 0;
          return;
        }
        if (moving) {
          view.walkTime += dt * 9;
          const swing = Math.sin(view.walkTime);
          p.legL.y = Math.min(0, swing) * 2.2;
          p.legR.y = Math.min(0, -swing) * 2.2;
          p.legL.x = swing * 0.8;
          p.legR.x = -swing * 0.8;
          p.armL.y = swing * 1.2;
          p.armR.y = -swing * 1.2;
          p.torso.y = -Math.abs(Math.cos(view.walkTime)) * 0.9;
          // screen-space direction decides front/back view and mirroring
          const sx = dx - dy;
          const sy = dx + dy;
          view.facingBack = sy < -0.001;
          if (Math.abs(sx) > 0.001) view.flip = sx < 0 ? -1 : 1;
        } else {
          p.legL.y = 0;
          p.legR.y = 0;
          p.legL.x = 0;
          p.legR.x = 0;
          p.armL.y = Math.sin(t * 1.4) * 0.3;
          p.armR.y = Math.sin(t * 1.4) * 0.3;
          p.torso.y = Math.sin(t * 1.6) * 0.4;
          view.facingBack = false;
        }
        p.face.visible = !view.facingBack;
        p.backHair.visible = view.facingBack;
        p.standing.scale.x = view.flip;
      };

      let labelsShown = false;
      const tick = (ticker: Pixi.Ticker) => {
        const dt = Math.min(ticker.deltaMS / 1000, 0.1);
        clock += dt;
        if (labelsVisible() !== labelsShown) {
          labelsShown = labelsVisible();
          updateSelection();
        }
        for (const view of views.values()) {
          let moving = false;
          let dirX = 0;
          let dirY = 0;
          if (view.path.length > 0) {
            moving = true;
            let remaining = 2.4 * dt;
            while (remaining > 0 && view.path.length > 0) {
              const next = view.path[0];
              const dx = next.x - view.current.x;
              const dy = next.y - view.current.y;
              const distance = Math.hypot(dx, dy);
              if (distance > 0.001) {
                dirX = dx / distance;
                dirY = dy / distance;
              }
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
          animatePerson(view, dt, moving, dirX, dirY);
          view.bubble.y = -40 + Math.sin(clock * 2.2 + view.phase) * 1.2 + (isSeated(view) ? 3 : 0);
          placeView(view);
        }
        // screens flicker gently; LEDs blink
        if (Math.floor(clock * 4) !== Math.floor((clock - dt) * 4)) paintScreens();
        for (const led of leds) {
          if (Math.floor(clock * 3 + led.seed) !== Math.floor((clock - dt) * 3 + led.seed)) {
            paintServerLeds(led, clock);
          }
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
