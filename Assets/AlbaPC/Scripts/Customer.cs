using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.AI;
using B = AlbaPC.BodyRig.B;

namespace AlbaPC
{
    /// <summary>
    /// A PC-bang customer: comes in through the door, logs in at the kiosk, walks to a clean seat, pulls the chair out,
    /// sits down, scoots in, puts the headset on and plays (screen boots up). When the session ends: headset onto the
    /// keyboard, screen off, stands up pushing the chair back and leaves - the seat stays Dirty until it is cleaned.
    /// Everything is procedural (BodyRig) so all 20 body types share the same motion.
    /// Driven by Tick(dt) so the same code runs in play mode and in editor previews.
    /// </summary>
    public class Customer : MonoBehaviour
    {
        public CustomerManager manager;
        public Seat seat;
        public float walkSpeed = 1.15f;

        BodyRig rig;
        System.Random rng;
        IEnumerator routine;
        readonly Stack<IEnumerator> stack = new Stack<IEnumerator>();
        float dt, clock;
        public string Phase { get; private set; } = "";

        // ---- pose controls written by the behaviour routine ----
        float sit;                 // 0 stand .. 1 seated
        Vector3 seatHips;          // world position of the hips when seated
        float walkAmt, walkPhase;  // walk cycle
        float lean;                // extra torso lean forward (deg)
        float leanAuto;            // automatic lean so the hands reach the desk
        Vector3 lT, rT; float lW, rW; Quaternion lRot = Quaternion.identity, rRot = Quaternion.identity;
        bool lRotOn, rRotOn;
        float feetW;               // planted feet IK
        Vector3 lFoot, rFoot;      // planted feet, world
        float headTurn, headNod;
        float gaming;              // 0..1 gaming micro motion
        float curlL, curlR;

        // ---- headset ----
        enum HS { Away, InHand, OnHead, ToKeyboard }
        HS hs = HS.Away; float hsBlend;
        Vector3 hsHandPos; Quaternion hsHandRot; bool hsLeftHand;
        Vector3 hsFromPos; Quaternion hsFromRot;

        public bool Done { get; private set; }

        public bool NoHeadset;

        public void Init(CustomerManager mgr, Transform model, int seed)
        {
            manager = mgr;
            rng = new System.Random(seed);
            rig = new BodyRig(transform, model);
            // elementary-school kids play without the headset (it does not fit their heads)
            var mn = model.name.ToLowerInvariant(); NoHeadset = mn.StartsWith("kid") || mn.Contains("child");
            walkSpeed = 1.05f + (float)rng.NextDouble() * 0.25f;
            if (rig.height < 1.45f) walkSpeed *= 0.9f;
        }

        float R(float a, float b) => a + (float)rng.NextDouble() * (b - a);

        // ======================================================================== driving
        public void StartVisit(Seat s, Vector3 spawn, Vector3 door, Vector3? kiosk, Quaternion kioskFacing, Vector3 exit, float session)
        {
            seat = s; s.Reserve(this);
            transform.position = spawn; transform.rotation = Quaternion.LookRotation(door - spawn);
            routine = Visit(door, kiosk, kioskFacing, exit, session);
        }

        /// <summary>start already seated and playing (customers present when the shift starts)</summary>
        public void StartSeated(Seat s, Vector3 exit, float session)
        {
            seat = s; s.Reserve(this); s.MarkOccupied(this);
            s.SetChair(Seat.ChairSitting, 0f);
            PlaceSeated();
            sit = 1f; feetW = 1f; gaming = 1f;
            if (!NoHeadset) { hs = HS.OnHead; hsBlend = 1f; }
            s.SetScreen(true, true);
            routine = SeatedThenLeave(exit, session);
        }

        public void Tick(float deltaTime)
        {
            if (rig == null || !rig.Valid || Done) return;
            dt = deltaTime; clock += deltaTime;
            if (routine != null) { stack.Clear(); stack.Push(routine); routine = null; }
            // nested IEnumerators run like Unity coroutines (each 'yield return null' = one frame)
            int guard = 0;
            while (stack.Count > 0 && guard++ < 64)
            {
                var top = stack.Peek();
                if (!top.MoveNext()) { stack.Pop(); if (stack.Count == 0) Done = true; continue; }
                if (top.Current is IEnumerator inner) { stack.Push(inner); continue; }
                break;
            }
            Compose();
        }

        void Update() { if (Application.isPlaying) Tick(Time.deltaTime); }

        // ======================================================================== behaviour
        IEnumerator Visit(Vector3 door, Vector3? kiosk, Quaternion kioskFacing, Vector3 exit, float session)
        {
            Phase = "enter";
            yield return WalkTo(door);
            if (kiosk.HasValue)
            {
                Phase = "kiosk";
                yield return WalkTo(kiosk.Value);
                yield return TurnTo(kioskFacing, 0.5f);
                yield return UseKiosk();
            }
            Phase = "to seat";
            Vector3 approach = seat.P(new Vector3(1.05f, 0f, 0.05f));
            yield return WalkTo(approach);
            yield return TurnTo(seat.FacingRot, 0.45f);
            yield return PullChairAndSit();
            yield return PutHeadsetOn();
            yield return SeatedThenLeave(exit, session);
        }

        IEnumerator SeatedThenLeave(Vector3 exit, float session)
        {
            Phase = "gaming";
            seat.MarkOccupied(this);
            for (float t = 0; t < session; t += dt) { gaming = Mathf.MoveTowards(gaming, 1f, dt); yield return null; }
            yield return TakeHeadsetOff();
            yield return StandUpAndLeave();
            seat.MarkDirty();
            seat = null;
            Phase = "leaving";
            yield return WalkTo(exit);
        }

        // ---- walking ----
        readonly List<Vector3> path = new List<Vector3>();
        IEnumerator WalkTo(Vector3 target)
        {
            path.Clear();
            var np = new NavMeshPath();
            if (NavMesh.SamplePosition(transform.position, out var a, 1.0f, NavMesh.AllAreas) &&
                NavMesh.SamplePosition(target, out var b, 1.0f, NavMesh.AllAreas) &&
                NavMesh.CalculatePath(a.position, b.position, NavMesh.AllAreas, np) && np.status != NavMeshPathStatus.PathInvalid)
            {
                for (int i = 1; i < np.corners.Length; i++) path.Add(np.corners[i]);
                path[path.Count - 1] = new Vector3(target.x, path[path.Count - 1].y, target.z);
            }
            else path.Add(target);
            yield return FollowPath(path, walkSpeed);
        }

        IEnumerator FollowPath(List<Vector3> pts, float speed, bool faceMotion = true, Quaternion? endFacing = null)
        {
            feetW = 0f;
            foreach (var p0 in pts)
            {
                var p = new Vector3(p0.x, transform.position.y, p0.z);
                while (true)
                {
                    var to = p - transform.position; to.y = 0;
                    float dist = to.magnitude;
                    if (dist < 0.04f) break;
                    walkAmt = Mathf.MoveTowards(walkAmt, 1f, dt * 3f);
                    float v = speed * Mathf.Lerp(0.4f, 1f, walkAmt);
                    if (dist < 0.4f && p0 == pts[pts.Count - 1]) v *= Mathf.Lerp(0.45f, 1f, dist / 0.4f);
                    float step = Mathf.Min(dist, v * dt);
                    transform.position += to / dist * step;
                    AdvanceStride(step);
                    if (faceMotion)
                    {
                        var want = Quaternion.LookRotation(to / dist);
                        transform.rotation = Quaternion.RotateTowards(transform.rotation, want, 300f * dt);
                    }
                    else if (endFacing.HasValue)
                        transform.rotation = Quaternion.RotateTowards(transform.rotation, endFacing.Value, 140f * dt);
                    yield return null;
                }
            }
            // settle: finish the step, plant the feet
            for (float t = 0; t < 0.3f; t += dt) { walkAmt = Mathf.MoveTowards(walkAmt, 0f, dt * 4f); yield return null; }
            walkAmt = 0f; PlantFeet();
        }

        void AdvanceStride(float dist)
        {
            float stride = Mathf.Max(0.9f, (rig.thigh + rig.shin) * 1.55f);    // metres per full cycle (two steps)
            walkPhase = Mathf.Repeat(walkPhase + dist / stride, 1f);
        }

        IEnumerator TurnTo(Quaternion want, float time)
        {
            var from = transform.rotation;
            float ang = Quaternion.Angle(from, want);
            time = Mathf.Max(time, ang / 220f);
            for (float t = 0; t < time; t += dt)
            {
                transform.rotation = Quaternion.Slerp(from, want, Smooth(t / time));
                walkAmt = ang > 25f ? 0.35f * Mathf.Sin(t / time * Mathf.PI) : 0f;      // small shuffle steps while turning
                if (walkAmt > 0) AdvanceStride(dt * 0.4f);
                yield return null;
            }
            transform.rotation = want; walkAmt = 0f; PlantFeet();
        }

        void PlantFeet()
        {
            lFoot = transform.TransformPoint(new Vector3(-0.1f, rig.ankleH, 0.02f));
            rFoot = transform.TransformPoint(new Vector3(0.1f, rig.ankleH, 0.02f));
            feetW = 1f;
        }

        // ---- kiosk ----
        IEnumerator UseKiosk()
        {
            var screen = manager.kioskTouch;
            for (float t = 0; t < 3.2f; t += dt)
            {
                float reach = Mathf.Clamp01(t / 0.6f) * Mathf.Clamp01((3.2f - t) / 0.5f);
                float tap = Mathf.Max(0f, Mathf.Sin(t * 5.5f)) * 0.025f;
                rT = screen + transform.forward * (0.02f - tap) + transform.right * (0.05f * Mathf.Sin(t * 1.3f)) + Vector3.up * 0.03f * Mathf.Sin(t * 2.1f);
                rW = Smooth(reach); rRotOn = true; rRot = BodyRig.Yaw(-80f) * BodyRig.Roll(-25f);
                curlR = 0.6f * rW;
                headNod = 12f * rW;
                yield return null;
            }
            rW = 0f; curlR = 0f; headNod = 0f; rRotOn = false;
        }

        // ---- chair & sitting (seat local: desk edge x = 0, user faces -x) ----
        IEnumerator PullChairAndSit()
        {
            Phase = "pull chair";
            Vector3 c0 = seat.ChairLocal; float y0 = seat.ChairYaw;
            Vector3 c1 = Seat.ChairPulled + new Vector3(R(-0.03f, 0.05f), 0f, R(-0.03f, 0.03f)); float y1 = R(-8f, 8f);
            Vector3 me0 = seat.transform.InverseTransformPoint(transform.position);
            Vector3 me1 = me0 + new Vector3(0.28f, 0f, 0f);
            // reach for the backrest
            for (float t = 0; t < 0.55f; t += dt)
            {
                float k = Smooth(t / 0.55f);
                GripChair(k); lean = 12f * k;
                yield return null;
            }
            // pull it out, stepping back
            for (float t = 0; t < 1.1f; t += dt)
            {
                float k = Smooth(t / 1.1f);
                var cp = Vector3.Lerp(c0, c1, k);
                seat.SetChair(cp, Mathf.Lerp(y0, y1, k));
                var prev = transform.position;
                transform.position = seat.P(Vector3.Lerp(me0, me1, k));
                walkAmt = 0.3f * Mathf.Sin(k * Mathf.PI); feetW = 0f;
                AdvanceStride((transform.position - prev).magnitude * 2.2f);
                GripChair(1f);
                yield return null;
            }
            walkAmt = 0f; PlantFeet();
            for (float t = 0; t < 0.35f; t += dt) { GripChair(1f - Smooth(t / 0.35f)); lean = 12f * (1f - Smooth(t / 0.35f)); yield return null; }
            lW = rW = 0f; curlL = curlR = 0f; lean = 0f;

            // walk around the chair to stand in front of it
            Phase = "sit down";
            var around = new List<Vector3> {
                seat.P(new Vector3(1.12f, 0f, 0.42f)), seat.P(new Vector3(0.62f, 0f, 0.45f)), seat.P(new Vector3(0.16f, 0f, 0.12f)) };
            yield return FollowPath(around, walkSpeed * 0.7f);
            yield return TurnTo(seat.FacingRot, 0.5f);
            transform.position = seat.P(new Vector3(0.14f, 0f, seat.ChairLocal.z * 0.7f));
            PlantFeet();

            // sit down: hips travel back onto the seat, a hand on the armrest
            Vector3 standHips = transform.TransformPoint(rig.hipsBind);
            for (float t = 0; t < 1.35f; t += dt)
            {
                float k = Smooth(t / 1.35f);
                seatHips = Vector3.Lerp(standHips, SeatHipsWorld(), SitCurve(k));
                sit = k;
                lean = 28f * Mathf.Sin(k * Mathf.PI) * 0.9f;      // torso tips forward while lowering
                var arm = seat.ChairPoint(new Vector3(0.0f, 0.75f, -0.3f));
                lT = arm; lW = 0.85f * Mathf.Sin(Mathf.Clamp01(k * 1.3f) * Mathf.PI); curlL = 0.5f * lW;
                yield return null;
            }
            lW = 0f; curlL = 0f; lean = 0f; sit = 1f;

            // scoot in towards the desk (feet push, chair rolls)
            Phase = "scoot in";
            Vector3 cs = seat.ChairLocal; float ys = seat.ChairYaw;
            Vector3 ce = Seat.ChairSitting + new Vector3(R(-0.02f, 0.04f), 0, 0);
            Vector3 f0 = seat.transform.InverseTransformPoint(transform.position);
            Vector3 f1 = f0 + (ce - cs); f1.y = 0;
            for (float t = 0; t < 0.9f; t += dt)
            {
                float k = Smooth(t / 0.9f);
                seat.SetChair(Vector3.Lerp(cs, ce, k), Mathf.Lerp(ys, 0f, k));
                transform.position = seat.P(Vector3.Lerp(f0, f1, k));
                seatHips = SeatHipsWorld();
                // feet shuffle with the chair
                float hop = Mathf.Max(0, Mathf.Sin(k * Mathf.PI * 2f)) * 0.04f;
                PlantFeetSeated(hop);
                yield return null;
            }
            PlaceSeated();
        }

        void GripChair(float w)
        {
            float gy = Mathf.Min(1.27f, rig.shoulderH - 0.06f);
            lT = seat.ChairPoint(new Vector3(0.36f + (gy - 0.6f) * 0.2f, gy, -0.17f));
            rT = seat.ChairPoint(new Vector3(0.36f + (gy - 0.6f) * 0.2f, gy, 0.17f));
            lW = rW = w; curlL = curlR = 0.8f * w;
            lRotOn = rRotOn = false;
        }

        Vector3 SeatHipsWorld() => seat.ChairPoint(new Vector3(0.05f, 0.555f + 0.075f * Mathf.Clamp(rig.height / 1.7f, 0.7f, 1.2f), 0f));
        static float SitCurve(float k) => k < 0.5f ? 2f * k * k : 1f - Mathf.Pow(-2f * k + 2f, 2f) / 2f;

        void PlaceSeated()
        {
            transform.rotation = seat.FacingRot;
            seatHips = SeatHipsWorld();
            var fwd = seat.Facing;
            var p = seatHips + fwd * (rig.thigh * 1.0f); p.y = seat.transform.position.y;
            transform.position = p;
            PlantFeetSeated(0f);
        }

        void PlantFeetSeated(float lift)
        {
            // feet slightly in front of the knees, shoulder width
            float spread = 0.11f + rig.thigh * 0.05f;
            lFoot = transform.TransformPoint(new Vector3(-spread, rig.ankleH + lift, 0.12f));
            rFoot = transform.TransformPoint(new Vector3(spread, rig.ankleH + lift * 0.3f, 0.07f));
            feetW = 1f;
        }

        // ---- headset ----
        IEnumerator PutHeadsetOn()
        {
            Phase = "headset on";
            if (NoHeadset)
            {
                seat.SetScreen(true);
                for (float t = 0; t < 0.8f; t += dt) { gaming = Smooth(t / 0.8f); yield return null; }
                gaming = 1f;
                yield break;
            }
            var hset = seat.headset;
            // reach for the hook with the right hand, leaning in
            for (float t = 0; t < 1.0f; t += dt)
            {
                float k = Smooth(t / 1.0f);
                rT = seat.HookPos + Vector3.down * 0.03f; rW = k; curlR = 0.7f * k; rRotOn = false;
                lean = 22f * k; headNod = 10f * k;
                yield return null;
            }
            // grab
            hs = HS.InHand; hsLeftHand = false;
            var hand = rig[B.RHand];
            hsHandPos = hand.InverseTransformPoint(hset.position); hsHandRot = Quaternion.Inverse(hand.rotation) * hset.rotation;
            // bring it to the head, the left hand joins to spread the band
            for (float t = 0; t < 1.3f; t += dt)
            {
                float k = Smooth(t / 1.3f);
                lean = 22f * (1f - k) + 2f * k; headNod = 10f * (1f - k);
                var ear = HeadPoint(new Vector3(0.11f, 0.02f, 0f));
                var earL = HeadPoint(new Vector3(-0.11f, 0.02f, 0f));
                rT = Vector3.Lerp(seat.HookPos, ear + Vector3.up * 0.06f, k); rW = 1f;
                lT = earL + Vector3.up * 0.06f; lW = Smooth(Mathf.Clamp01((k - 0.4f) / 0.6f)); curlL = 0.5f * lW;
                hsBlend = Smooth(Mathf.Clamp01((k - 0.55f) / 0.45f));     // from "in hand" to "on head"
                yield return null;
            }
            hs = HS.OnHead; hsBlend = 1f;
            // settle the cups, then hands to keyboard and mouse - the PC boots
            seat.SetScreen(true);
            for (float t = 0; t < 0.5f; t += dt)
            {
                rT = HeadPoint(new Vector3(0.12f, -0.03f, 0f)); lT = HeadPoint(new Vector3(-0.12f, -0.03f, 0f)); rW = lW = 1f;
                yield return null;
            }
            for (float t = 0; t < 0.8f; t += dt)
            {
                float k = Smooth(t / 0.8f);
                gaming = k;
                lW = rW = 1f - k;
                yield return null;
            }
            gaming = 1f;
        }

        IEnumerator TakeHeadsetOff()
        {
            Phase = "headset off";
            if (NoHeadset)
            {
                for (float t = 0; t < 0.6f; t += dt) { gaming = 1f - Smooth(t / 0.6f); yield return null; }
                seat.SetScreen(false); gaming = 0f;
                yield break;
            }
            for (float t = 0; t < 0.7f; t += dt)
            {
                float k = Smooth(t / 0.7f);
                gaming = 1f - k;
                rT = Vector3.Lerp(rig.P(B.RHand), HeadPoint(new Vector3(0.12f, -0.02f, 0f)), k);
                lT = Vector3.Lerp(rig.P(B.LHand), HeadPoint(new Vector3(-0.12f, -0.02f, 0f)), k);
                rW = lW = 1f; curlL = curlR = 0.4f;
                yield return null;
            }
            seat.SetScreen(false);
            gaming = 0f;
            var hand = rig[B.RHand];
            hs = HS.InHand; hsBlend = 0f;
            hsHandPos = hand.InverseTransformPoint(seat.headset.position); hsHandRot = Quaternion.Inverse(hand.rotation) * seat.headset.rotation;
            var startHand = rig.P(B.RHand);
            var drop = seat.P(Seat.HeadsetOnKeyboard) + Vector3.up * 0.08f;
            for (float t = 0; t < 1.1f; t += dt)
            {
                float k = Smooth(t / 1.1f);
                rT = Vector3.Lerp(startHand, drop, k) + Vector3.up * 0.12f * Mathf.Sin(k * Mathf.PI);
                lT = HeadPoint(new Vector3(-0.12f, -0.02f, 0f)); lW = 1f - k;
                lean = 14f * k;
                yield return null;
            }
            // let go: the headset drops onto the keyboard
            hs = HS.ToKeyboard; hsBlend = 0f;
            hsFromPos = seat.headset.position; hsFromRot = seat.headset.rotation;
            for (float t = 0; t < 0.35f; t += dt) { hsBlend = Smooth(t / 0.35f); rW = 1f - hsBlend; lean = 14f * (1 - hsBlend); yield return null; }
            hs = HS.Away; seat.HeadsetToKeyboard();
            rW = lW = 0f; curlL = curlR = 0f; lean = 0f;
        }

        IEnumerator StandUpAndLeave()
        {
            Phase = "stand up";
            Vector3 cs = seat.ChairLocal; float ys = seat.ChairYaw;
            // the chair stays out: pushed back and a little turned
            Vector3 ce = new Vector3(R(0.72f, 0.95f), 0f, R(-0.16f, 0.16f)); float ye = R(-35f, 35f);
            Vector3 hips0 = seatHips;
            // feet come back under the body, hands push on the desk edge
            for (float t = 0; t < 0.5f; t += dt)
            {
                float k = Smooth(t / 0.5f);
                lean = 25f * k;
                lT = seat.P(new Vector3(0.02f, 0.76f, -0.25f)); rT = seat.P(new Vector3(0.02f, 0.76f, 0.25f)); lW = rW = k; curlL = curlR = 0.3f;
                yield return null;
            }
            Vector3 standAt = seat.P(new Vector3(0.18f, 0f, cs.z * 0.5f));
            Vector3 root0 = transform.position;
            for (float t = 0; t < 1.2f; t += dt)
            {
                float k = Smooth(t / 1.2f);
                float kc = Smooth(Mathf.Clamp01(t / 0.8f));
                seat.SetChair(Vector3.Lerp(cs, ce, kc), Mathf.Lerp(ys, ye, kc));
                transform.position = Vector3.Lerp(root0, standAt, Smooth(Mathf.Clamp01(t / 0.45f)));
                if (t < 0.45f) PlantFeet();
                var standHips = transform.TransformPoint(rig.hipsBind);
                seatHips = Vector3.Lerp(hips0, standHips, SitCurve(k));
                sit = 1f - k;
                lean = 25f * (1f - k) + 25f * Mathf.Sin(k * Mathf.PI) * 0.5f;
                lW = rW = 1f - Smooth(Mathf.Clamp01((k - 0.3f) / 0.4f));
                yield return null;
            }
            sit = 0f; lean = 0f; lW = rW = 0f; curlL = curlR = 0f;
            // step out around the chair into the aisle
            var side = R(0, 1) > 0.5f ? 1f : -1f;
            var outPts = new List<Vector3> { seat.P(new Vector3(0.35f, 0f, 0.48f * side)), seat.P(new Vector3(1.2f, 0f, 0.5f * side)) };
            yield return FollowPath(outPts, walkSpeed * 0.75f);
        }

        // ======================================================================== pose composition
        Vector3 HeadPoint(Vector3 charLocal)
        {
            var f = rig.Frame(B.Head);
            return rig.P(B.Head) + f * (charLocal + new Vector3(0, HeadEarUp, 0));
        }
        float HeadEarUp => 0.075f * Mathf.Sqrt(Mathf.Clamp(rig.height / 1.7f, 0.6f, 1.2f));

        void Compose()
        {
            rig.ResetPose();
            float w = walkAmt, ph = walkPhase * Mathf.PI * 2f;
            float st = 1f - sit;

            // ---------------- legs / hips ----------------
            float swing = 24f * w, s1 = Mathf.Sin(ph), c1 = Mathf.Cos(ph);
            float lTh = swing * s1, rTh = -swing * s1;
            float lKn = 6f * w + 48f * w * Mathf.Pow(Mathf.Max(0f, c1), 1.6f) + 4f;
            float rKn = 6f * w + 48f * w * Mathf.Pow(Mathf.Max(0f, -c1), 1.6f) + 4f;
            // seated: thighs forward, knees bent (refined by the feet IK)
            float sTh = 86f, sKn = 84f;
            rig.Set(B.LUpLeg, BodyRig.Pitch(Mathf.Lerp(lTh, sTh, sit)) * BodyRig.Roll(-4f - 3f * sit));
            rig.Set(B.RUpLeg, BodyRig.Pitch(Mathf.Lerp(rTh, sTh, sit)) * BodyRig.Roll(4f + 3f * sit));
            rig.Set(B.LLeg, BodyRig.Pitch(-Mathf.Lerp(lKn, sKn, sit)));
            rig.Set(B.RLeg, BodyRig.Pitch(-Mathf.Lerp(rKn, sKn, sit)));
            rig.Set(B.LFoot, BodyRig.Pitch(Mathf.Lerp(-lTh + lKn - 4f, 2f, sit)));
            rig.Set(B.RFoot, BodyRig.Pitch(Mathf.Lerp(-rTh + rKn - 4f, 2f, sit)));

            var standHips = rig.hipsBind + new Vector3(0f, -0.012f - 0.022f * w * (0.5f + 0.5f * Mathf.Cos(2f * ph)), 0f);
            standHips += new Vector3(0.015f * w * s1, 0f, 0f);
            var seated = transform.InverseTransformPoint(seatHips);
            rig.hips = sit > 0.001f ? Vector3.Lerp(standHips, seated, Mathf.Clamp01(sit * 1.05f)) : standHips;
            if (sit > 0f && sit < 1f) rig.hips = transform.InverseTransformPoint(seatHips);
            rig.Set(B.Hips, BodyRig.Yaw(6f * w * s1) * BodyRig.Lean(-6f * sit));

            // ---------------- torso / head ----------------
            float breath = Mathf.Sin(clock * 1.6f) * 0.8f;
            float game = gaming;
            float gameLean = game * (Mathf.Sin(clock * 0.21f) * 4f + Mathf.Sin(clock * 0.53f + 1f) * 2f);
            leanAuto = Mathf.MoveTowards(leanAuto, NeededLean(), 40f * Mathf.Max(dt, 0.001f));
            float totalLean = lean + leanAuto + gameLean - 7f * sit * (1f - Mathf.Clamp01(lean / 15f));
            rig.Set(B.Spine, BodyRig.Yaw(-4f * w * s1) * BodyRig.Lean(totalLean * 0.45f + 3f * w + breath * 0.3f));
            rig.Set(B.Spine1, BodyRig.Lean(totalLean * 0.3f + breath * 0.3f));
            rig.Set(B.Spine2, BodyRig.Lean(totalLean * 0.25f + breath * 0.4f));
            float look = game * (Mathf.Sin(clock * 0.37f) * 5f + Mathf.Sin(clock * 1.1f) * 1.5f);
            float nod = headNod - totalLean * 0.45f + game * (6f + Mathf.Sin(clock * 0.8f) * 2f) + 3f * w;
            rig.Set(B.Neck, BodyRig.Yaw(look * 0.4f + headTurn * 0.4f) * BodyRig.Lean(nod * 0.4f));
            rig.Set(B.Head, BodyRig.Yaw(look * 0.6f + headTurn * 0.6f) * BodyRig.Lean(nod * 0.6f));

            // ---------------- arms (FK base: relaxed, swinging) ----------------
            float aSw = 18f * w;
            float restDown = Mathf.Lerp(78f, 70f, sit);
            rig.Set(B.LArm, BodyRig.Pitch(-aSw * s1 + 14f * sit) * BodyRig.Roll(restDown));
            rig.Set(B.RArm, BodyRig.Pitch(aSw * s1 + 14f * sit) * BodyRig.Roll(-restDown));
            float elb = 12f + 10f * w + 55f * sit;
            rig.Set(B.LForeArm, BodyRig.Yaw(elb + 8f * w * Mathf.Max(0, s1)));
            rig.Set(B.RForeArm, BodyRig.Yaw(-elb - 8f * w * Mathf.Max(0, -s1)));
            rig.Set(B.LShoulder, BodyRig.Roll(2f));
            rig.Set(B.RShoulder, BodyRig.Roll(-2f));
            rig.Apply();

            // ---------------- feet IK ----------------
            if (feetW > 0.001f)
            {
                var fw = transform.forward; var up = Vector3.up;
                BodyRigLeg(true, lFoot, fw, feetW * (1f - w));
                BodyRigLeg(false, rFoot, fw, feetW * (1f - w));
            }

            // ---------------- hands ----------------
            float gl = 0f, gr = 0f;
            Vector3 gLT = default, gRT = default;
            if (seat != null && game > 0.001f)
            {
                // gaming: WASD + mouse with small movements
                float tl = Mathf.Max(0f, Mathf.Sin(clock * 7.3f)) * Mathf.Max(0f, Mathf.Sin(clock * 0.9f));
                gLT = seat.P(Seat.KeyboardHand + new Vector3(0.012f * Mathf.Sin(clock * 2.3f), 0.012f * tl, 0.015f * Mathf.Sin(clock * 1.7f)));
                gRT = seat.P(Seat.MouseHand + new Vector3(0.025f * Mathf.Sin(clock * 1.9f) + 0.01f * Mathf.Sin(clock * 6.1f),
                                                         0.004f * Mathf.Max(0, Mathf.Sin(clock * 9f)),
                                                         0.03f * Mathf.Sin(clock * 1.3f + 0.7f) + 0.008f * Mathf.Sin(clock * 7.7f)));
                gl = gr = game;
            }
            var sf = transform.rotation;
            Vector3 lHint = rig.P(B.LArm) + sf * new Vector3(-0.35f, -0.35f, -0.25f);
            Vector3 rHint = rig.P(B.RArm) + sf * new Vector3(0.35f, -0.35f, -0.25f);
            Quaternion palmDownL = BodyRig.Yaw(78f);      // hand points forward (slightly inwards), palm down
            Quaternion palmDownR = BodyRig.Yaw(-78f);
            Quaternion charInv = Quaternion.Inverse(transform.rotation);
            if (gl > 0.001f)
            {
                Quaternion deskRot = charInv * seat.FacingRot;
                rig.ArmIK(true, Vector3.Lerp(gLT, lT, lW), lHint, Mathf.Max(gl, lW), lW > 0.5f ? (Quaternion?)null : deskRot * palmDownL);
                rig.ArmIK(false, Vector3.Lerp(gRT, rT, rW), rHint, Mathf.Max(gr, rW), rW > 0.5f ? (Quaternion?)null : deskRot * palmDownR);
            }
            else
            {
                if (lW > 0.001f) rig.ArmIK(true, lT, lHint, lW, lRotOn ? lRot : (Quaternion?)null);
                if (rW > 0.001f) rig.ArmIK(false, rT, rHint, rW, rRotOn ? rRot : (Quaternion?)null);
            }
            rig.CurlFingers(Mathf.Max(curlL, 0.45f * gl) + 0.15f, Mathf.Max(curlR, 0.55f * gr) + 0.15f);

            UpdateHeadset();
        }

        void BodyRigLeg(bool left, Vector3 foot, Vector3 fwd, float w)
        {
            var hip = rig.P(left ? B.LUpLeg : B.RUpLeg);
            var hint = Vector3.Lerp(hip, foot, 0.5f) + fwd * 0.6f + Vector3.up * 0.1f * sit;
            rig.LegIK(left, foot, hint, w);
        }

        /// <summary>leans the torso forward when the hands could not reach the desk otherwise</summary>
        float NeededLean()
        {
            if (seat == null || (gaming < 0.01f && lW < 0.01f && rW < 0.01f) || sit < 0.5f) return 0f;
            float arm = (rig.upperArm + rig.foreArm) * 0.93f;
            var target = gaming > 0.5f ? seat.P(Seat.KeyboardHand) : lT;
            float need = Vector3.Distance(rig.P(B.LArm), target) - arm;
            return Mathf.Clamp(need * 120f + leanAuto, 0f, 25f);
        }

        void UpdateHeadset()
        {
            if (seat == null || seat.headset == null) return;
            var hset = seat.headset;
            if (hs == HS.Away) return;
            // worn pose: band over the head, cups on the ears (headset local z = ear axis, y = up)
            var hf = rig.Frame(B.Head);
            var wornPos = rig.P(B.Head) + hf * new Vector3(0f, HeadEarUp + 0.105f, 0.04f);
            var wornRot = hf * Quaternion.LookRotation(Vector3.right, Vector3.up);
            if (hs == HS.OnHead) { hset.SetPositionAndRotation(wornPos, wornRot); return; }
            if (hs == HS.InHand)
            {
                var hand = rig[hsLeftHand ? B.LHand : B.RHand];
                var hp = hand.TransformPoint(hsHandPos); var hr = hand.rotation * hsHandRot;
                hset.SetPositionAndRotation(Vector3.Lerp(hp, wornPos, hsBlend), Quaternion.Slerp(hr, wornRot, hsBlend));
                return;
            }
            if (hs == HS.ToKeyboard)
            {
                hset.SetPositionAndRotation(Vector3.Lerp(hsFromPos, seat.P(Seat.HeadsetOnKeyboard), hsBlend),
                                            Quaternion.Slerp(hsFromRot, seat.KeyboardHeadsetRot, hsBlend));
            }
        }

        static float Smooth(float x) { x = Mathf.Clamp01(x); return x * x * (3f - 2f * x); }
    }
}
