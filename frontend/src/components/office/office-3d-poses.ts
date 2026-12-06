// Activity poses for the procedural office figures. Each frame an activity gives a target pose
// (joint angles, sitting or standing, small loops such as typing, nodding or gesturing) and the
// figure eases toward it, so switching activity blends instead of snapping. Presentation only:
// an activity shows what the agent's state already is; it never changes the state.
import type { CharacterActivity } from "@/lib/office-characters";

import { SEAT_HEIGHT, type PersonRig } from "./office-3d-models";

/** The joint values a pose sets. Angles in radians; x bends forward, z swings out to the side. */
export type Pose = {
  hipsY: number;
  bodyY: number;
  legL: number;
  legR: number;
  shinL: number;
  shinR: number;
  spineX: number;
  spineY: number;
  armLx: number;
  armLz: number;
  armRx: number;
  armRz: number;
  foreL: number;
  foreR: number;
  headX: number;
  headY: number;
  headZ: number;
};

const KEYS = Object.keys({
  hipsY: 0,
  bodyY: 0,
  legL: 0,
  legR: 0,
  shinL: 0,
  shinR: 0,
  spineX: 0,
  spineY: 0,
  armLx: 0,
  armLz: 0,
  armRx: 0,
  armRz: 0,
  foreL: 0,
  foreR: 0,
  headX: 0,
  headY: 0,
  headZ: 0,
} satisfies Pose) as (keyof Pose)[];

export type PoseContext = {
  activity: CharacterActivity;
  seated: boolean;
  /** Seconds, already offset per figure so the crowd does not move in step. */
  t: number;
  /** Walk cycle phase (advances while walking). */
  walk: number;
  /** Something in the right hand (tablet, coffee, phone...). */
  holding: boolean;
  /** A briefcase in the left hand: that arm stays down while standing. */
  carryLeft?: boolean;
  /** Seated and thinking: a hand to the chin. */
  thinking?: boolean;
};

const STANDING: Pose = {
  hipsY: 0.42,
  bodyY: 0,
  legL: 0,
  legR: 0,
  shinL: 0,
  shinR: 0,
  spineX: 0,
  spineY: 0,
  armLx: 0,
  armLz: 0,
  armRx: 0,
  armRz: 0,
  foreL: -0.15,
  foreR: -0.15,
  headX: 0,
  headY: 0,
  headZ: 0,
};

/** Thighs on the seat, knees bent so the shins drop to the floor. */
function seatedLegs(pose: Pose) {
  pose.hipsY = SEAT_HEIGHT + 0.06;
  pose.legL = -Math.PI / 2 + 0.12;
  pose.legR = -Math.PI / 2 + 0.08;
  pose.shinL = Math.PI / 2 - 0.05;
  pose.shinR = Math.PI / 2 + 0.05;
}

/** Elbows bent, hands resting on the desk in front. */
function handsOnDesk(pose: Pose) {
  pose.armLx = -0.55;
  pose.armRx = -0.55;
  pose.foreL = -0.95;
  pose.foreR = -0.95;
}

/** Target pose for an activity at time `t`. */
export function targetPose({ activity, seated, t, walk, holding, carryLeft, thinking }: PoseContext): Pose {
  const pose: Pose = { ...STANDING };
  const breathe = Math.sin(t * 1.6) * 0.015;

  if (activity === "walking") {
    const swing = Math.sin(walk);
    pose.hipsY = 0.415 + Math.abs(Math.cos(walk)) * 0.025;
    pose.legL = swing * 0.5;
    pose.legR = -swing * 0.5;
    // the trailing leg bends at the knee
    pose.shinL = Math.max(0, -swing) * 0.7 + 0.05;
    pose.shinR = Math.max(0, swing) * 0.7 + 0.05;
    pose.spineX = 0.05;
    pose.armLx = -swing * 0.5;
    pose.armRx = holding ? -0.15 + swing * 0.08 : swing * 0.5;
    pose.foreL = -0.35;
    pose.foreR = holding ? -1.15 : -0.35;
    return pose;
  }

  if (seated) seatedLegs(pose);

  switch (activity) {
    case "typing": {
      // quick alternating taps on the keyboard, eyes on the screen
      handsOnDesk(pose);
      pose.spineX = 0.1;
      pose.armLx += Math.sin(t * 15) * 0.05;
      pose.armRx += Math.sin(t * 15 + 1.9) * 0.05;
      pose.foreL += Math.sin(t * 15) * 0.12;
      pose.foreR += Math.sin(t * 15 + 1.9) * 0.12;
      pose.headX = 0.12;
      pose.headY = Math.sin(t * 0.4) * 0.06;
      break;
    }
    case "working": {
      // hands on the desk, the right one on the mouse, now and then a look at notes
      handsOnDesk(pose);
      pose.spineX = seated ? 0.06 : 0.03;
      pose.armRz = Math.sin(t * 1.1) * 0.06;
      pose.foreR += Math.sin(t * 2.3) * 0.05;
      pose.headX = 0.08 + Math.max(0, Math.sin(t * 0.35)) * 0.12;
      pose.headY = Math.sin(t * 0.5) * 0.1;
      if (thinking) {
        // one hand up to the chin, head tilted
        pose.armRx = -0.9;
        pose.foreR = -2.0;
        pose.headX = -0.12 + Math.sin(t) * 0.05;
        pose.headY = Math.sin(t * 0.7) * 0.25;
      }
      if (!seated) {
        pose.armLx = Math.sin(t * 1.3) * 0.04;
        pose.foreL = -0.15;
      }
      break;
    }
    case "sitting": {
      // relaxed: leaning back a little, hands resting, looking around
      pose.spineX = seated ? -0.05 + breathe : breathe;
      pose.armLx = seated ? -0.35 : 0;
      pose.armRx = seated ? -0.35 : 0;
      pose.foreL = seated ? -0.6 : -0.15;
      pose.foreR = seated ? -0.6 : -0.15;
      pose.headY = Math.sin(t * 0.45) * 0.3;
      pose.headX = Math.sin(t * 0.3) * 0.05;
      break;
    }
    case "talking": {
      // the right hand gestures with the words, nods, small turns of the head
      pose.spineX = seated ? 0.03 : breathe;
      pose.armRx = -0.45 + Math.sin(t * 2.2) * 0.2;
      pose.armRz = 0.12 + Math.sin(t * 1.7) * 0.08;
      pose.foreR = -1.15 + Math.sin(t * 3.1) * 0.25;
      pose.armLx = seated ? -0.45 : Math.sin(t * 1.3) * 0.05;
      pose.foreL = seated ? -0.85 : -0.3 + Math.sin(t * 2.4 + 1) * 0.15;
      pose.headX = Math.sin(t * 3) * 0.06;
      pose.headY = Math.sin(t * 0.8) * 0.18;
      pose.headZ = Math.sin(t * 1.3) * 0.04;
      pose.bodyY = seated ? 0 : Math.abs(Math.sin(t * 2.2)) * 0.006;
      break;
    }
    case "presenting": {
      // standing tall, the right arm out toward the screen, sweeping slowly; head follows
      pose.spineY = 0.18;
      pose.spineX = -0.02;
      pose.armRx = -1.25 + Math.sin(t * 0.8) * 0.12;
      pose.armRz = 0.55 + Math.sin(t * 0.6) * 0.1;
      pose.foreR = -0.2;
      pose.armLx = -0.3;
      pose.foreL = -1.1;
      pose.headY = 0.35 + Math.sin(t * 0.8) * 0.12;
      pose.headX = Math.sin(t * 2.6) * 0.03;
      if (!seated) {
        // weight on one leg
        pose.legL = 0.04;
        pose.legR = -0.04;
        pose.shinR = 0.08;
      }
      break;
    }
    case "reading": {
      // both hands hold the tablet or notes up, head down; a page turns now and then
      pose.armLx = -0.5;
      pose.armRx = -0.5;
      pose.armLz = 0.15;
      pose.armRz = -0.15;
      pose.foreL = -1.3;
      const flip = Math.max(0, Math.sin(t * 0.9) - 0.92) * 6;
      pose.foreR = -1.3 - flip * 0.4;
      pose.headX = 0.3 + Math.sin(t * 0.5) * 0.03;
      pose.headY = Math.sin(t * 0.3) * 0.08;
      pose.spineX = seated ? 0.06 : 0.03;
      break;
    }
    case "meeting": {
      // listening: hands on the table (or at the sides standing), nodding, now and then a gesture
      if (seated) handsOnDesk(pose);
      pose.spineX = seated ? 0.04 : breathe;
      pose.headX = 0.04 + Math.max(0, Math.sin(t * 2.4)) * 0.07;
      pose.headY = Math.sin(t * 0.35) * 0.3;
      const speaking = Math.max(0, Math.sin(t * 0.45) - 0.55) * 2.2;
      pose.armRx += -0.3 * speaking + Math.sin(t * 2.5) * 0.1 * speaking;
      pose.foreR += -0.3 * speaking;
      break;
    }
    default: {
      // idle: standing easy, breathing, looking around; a held item stays up in front
      pose.spineX = breathe;
      pose.armLx = Math.sin(t * 1.3) * 0.04;
      pose.armRx = -Math.sin(t * 1.3) * 0.04;
      pose.headY = Math.sin(t * 0.5) * 0.2;
      if (seated) {
        handsOnDesk(pose);
        pose.headY = Math.sin(t * 0.4) * 0.15;
      }
    }
  }

  // standing with something in hand: keep it up in front unless the activity uses that arm
  if (!seated && holding && (activity === "idle" || activity === "meeting")) {
    pose.armRx = -0.2;
    pose.foreR = -1.25 + Math.sin(t * 0.9) * 0.05;
  }
  if (!seated && carryLeft) {
    pose.armLx = Math.sin(t * 1.3) * 0.04;
    pose.armLz = 0;
    pose.foreL = -0.15;
  }
  if (seated) pose.bodyY = Math.sin(t * 1.5) * 0.004;
  return pose;
}

/**
 * Ease the rig toward a target pose. `current` keeps the eased values between frames; it starts
 * as a copy of the first target. A higher rate follows faster (walking needs to keep up).
 */
export function applyPose(rig: PersonRig, target: Pose, current: Pose | null, dt: number, rate = 9): Pose {
  const now = current ?? { ...target };
  const k = 1 - Math.exp(-dt * rate);
  for (const key of KEYS) now[key] += (target[key] - now[key]) * k;
  rig.hips.position.y = now.hipsY;
  rig.body.position.y = now.bodyY;
  rig.legL.rotation.x = now.legL;
  rig.legR.rotation.x = now.legR;
  rig.shinL.rotation.x = now.shinL;
  rig.shinR.rotation.x = now.shinR;
  rig.spine.rotation.set(now.spineX, now.spineY, 0);
  rig.armL.rotation.set(now.armLx, 0, now.armLz);
  rig.armR.rotation.set(now.armRx, 0, now.armRz);
  rig.foreL.rotation.x = now.foreL;
  rig.foreR.rotation.x = now.foreR;
  rig.head.rotation.set(now.headX, now.headY, now.headZ);
  return now;
}
