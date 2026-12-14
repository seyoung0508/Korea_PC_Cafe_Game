using System.Collections.Generic;
using UnityEngine;

namespace AlbaPC
{
    public enum SeatState { Clean, Occupied, Dirty }

    /// <summary>
    /// One PC seat. Local frame (Unity): desk edge at x = 0, desk surface towards -x, the user faces -x,
    /// +z is the user's right hand side.
    ///   Clean    = chair pushed in, headset on its hook, screen off
    ///   Occupied = a customer sits and plays (headset on, screen on)
    ///   Dirty    = customer left: chair pulled out, headset dropped on the keyboard (cleaned up by the clean-up mini game)
    /// </summary>
    public class Seat : MonoBehaviour
    {
        public static readonly List<Seat> All = new List<Seat>();

        public Transform chair;
        public Transform headset;
        public Renderer screenRenderer;
        public int screenSlot = -1;
        public Material screenOff;
        public Material[] screenGames;

        public SeatState State { get; private set; } = SeatState.Clean;
        public Customer occupant;
        public bool Reserved => occupant != null;

        // ---- fixed points of the seat set (seat local) ----
        public static readonly Vector3 ChairTucked = new Vector3(0.17f, 0f, 0f);
        public static readonly Vector3 ChairPulled = new Vector3(0.58f, 0f, 0.02f);
        public static readonly Vector3 ChairSitting = new Vector3(0.21f, 0f, 0f);
        public static readonly Vector3 KeyboardHand = new Vector3(-0.15f, 0.79f, -0.11f);   // left hand on WASD
        public static readonly Vector3 MouseHand = new Vector3(-0.17f, 0.79f, 0.29f);       // right hand on the mouse
        public static readonly Vector3 HeadsetOnKeyboard = new Vector3(-0.31f, 0.83f, -0.03f);

        [SerializeField, HideInInspector] Vector3 hookPos; [SerializeField, HideInInspector] Quaternion hookRot; [SerializeField, HideInInspector] bool hookSet;
        Material screenLive; float screenLevel, screenTarget;

        /// <summary>remembers where the headset hangs (called by the scene builder while the headset is on its hook)</summary>
        public void RecordHook()
        {
            if (!headset) return;
            hookPos = transform.InverseTransformPoint(headset.position); hookRot = Quaternion.Inverse(transform.rotation) * headset.rotation; hookSet = true;
        }
        void Awake() { if (!hookSet) RecordHook(); }
        void OnEnable() { if (!All.Contains(this)) All.Add(this); }
        void OnDisable() { All.Remove(this); }

        public Vector3 P(Vector3 local) => transform.TransformPoint(local);
        public Vector3 Dir(Vector3 local) => transform.TransformDirection(local);
        /// <summary>direction the seated user looks (towards the monitor)</summary>
        public Vector3 Facing => -transform.right;
        public Quaternion FacingRot => Quaternion.LookRotation(Facing, Vector3.up);

        // ---- chair ----
        public void SetChair(Vector3 local, float yawDeg)
        {
            if (!chair) return;
            chair.position = P(new Vector3(local.x, 0f, local.z));
            chair.rotation = transform.rotation * Quaternion.Euler(0f, yawDeg, 0f);
        }
        public Vector3 ChairLocal => chair ? transform.InverseTransformPoint(chair.position) : ChairTucked;
        public float ChairYaw => chair ? Mathf.DeltaAngle(0f, (Quaternion.Inverse(transform.rotation) * chair.rotation).eulerAngles.y) : 0f;
        /// <summary>a point on the chair in chair-local coordinates (same axes as the seat: +x = backrest side)</summary>
        public Vector3 ChairPoint(Vector3 chairLocal) => chair ? chair.TransformPoint(chairLocal) : P(ChairTucked + chairLocal);

        // ---- headset ----
        public Vector3 HookPos => P(hookPos);
        public Quaternion HookRot => transform.rotation * hookRot;
        public void HeadsetToHook() { if (headset) headset.SetPositionAndRotation(HookPos, HookRot); }
        public Quaternion KeyboardHeadsetRot =>
            // lying on its side on the keyboard: ear cups along the seat's z axis, head band pointing into the desk
            transform.rotation * Quaternion.LookRotation(Vector3.forward, Vector3.left);
        public void HeadsetToKeyboard() { if (headset) headset.SetPositionAndRotation(P(HeadsetOnKeyboard), KeyboardHeadsetRot); }

        // ---- screen ----
        public void SetScreen(bool on, bool instant = false)
        {
            screenTarget = on ? 1f : 0f;
            if (instant) { screenLevel = screenTarget; ApplyScreen(); }
        }
        void Update() => Tick(Time.deltaTime);
        public void Tick(float dt)
        {
            if (Mathf.Approximately(screenLevel, screenTarget)) return;
            screenLevel = Mathf.MoveTowards(screenLevel, screenTarget, dt / (screenTarget > screenLevel ? 1.6f : 0.4f));
            ApplyScreen();
        }
        void ApplyScreen()
        {
            if (!screenRenderer || screenSlot < 0) return;
            var mats = screenRenderer.sharedMaterials;
            if (screenLevel <= 0.001f) { mats[screenSlot] = screenOff; screenRenderer.sharedMaterials = mats; return; }
            if (screenLive == null && screenGames != null && screenGames.Length > 0)
            {
                screenLive = new Material(screenGames[Random.Range(0, screenGames.Length)]) { name = "ScreenLive_" + name };
            }
            if (screenLive == null) return;
            // boot: dark -> logo glow -> the game (a slight overshoot reads as the panel waking up)
            float k = screenLevel < 0.35f ? screenLevel / 0.35f * 0.3f : Mathf.Lerp(0.3f, 1f, (screenLevel - 0.35f) / 0.65f);
            screenLive.SetColor("_EmissionColor", Color.white * (k * 1.25f));
            screenLive.SetColor("_BaseColor", Color.black);
            mats[screenSlot] = screenLive; screenRenderer.sharedMaterials = mats;
        }

        // ---- state ----
        public void MarkOccupied(Customer c) { occupant = c; State = SeatState.Occupied; }
        public void MarkDirty() { occupant = null; State = SeatState.Dirty; }
        public void Reserve(Customer c) { occupant = c; }

        /// <summary>Instantly restores the clean state (hook for the clean-up mini game).</summary>
        public void Clean()
        {
            SetChair(ChairTucked, 0f);
            HeadsetToHook();
            SetScreen(false, true);
            if (screenLive) { if (Application.isPlaying) Destroy(screenLive); else DestroyImmediate(screenLive); screenLive = null; }
            State = SeatState.Clean;
        }

        /// <summary>Leaves the seat the way a customer leaves it (used by tests / to start a shift with some mess).</summary>
        public void MessUp(System.Random rng)
        {
            float r() => (float)rng.NextDouble();
            SetChair(new Vector3(0.72f + r() * 0.25f, 0f, (r() - 0.5f) * 0.3f), (r() - 0.5f) * 60f);
            HeadsetToKeyboard();
            SetScreen(false, true);
            State = SeatState.Dirty;
        }
    }
}
