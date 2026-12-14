using System.Collections.Generic;
using UnityEngine;

namespace AlbaPC
{
    /// <summary>
    /// Procedural pose driver for the MPFB customers (mixamo bone names, T-pose rest).
    /// A pose is a set of rotation deltas per bone, written in character axes (x = right, y = up, z = forward)
    /// relative to the parent's posed frame, plus the hips position in character space. Two-bone IK refines
    /// hands and feet afterwards. No Animator / avatar needed, works for every body size.
    /// </summary>
    public class BodyRig
    {
        public enum B { Hips, Spine, Spine1, Spine2, Neck, Head, LShoulder, LArm, LForeArm, LHand, RShoulder, RArm, RForeArm, RHand,
                        LUpLeg, LLeg, LFoot, LToe, RUpLeg, RLeg, RFoot, RToe, Count }
        static readonly string[] Names = { "Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
            "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand", "RightShoulder", "RightArm", "RightForeArm", "RightHand",
            "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase", "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase" };
        static readonly int[] Parent = { -1, 0, 1, 2, 3, 4, 3, 6, 7, 8, 3, 10, 11, 12, 0, 14, 15, 16, 0, 18, 19, 20 };
        public const int N = (int)B.Count;

        public readonly Transform root;
        public readonly Transform[] t = new Transform[N];
        readonly Quaternion[] bind = new Quaternion[N];
        readonly Quaternion[] acc = new Quaternion[N];
        public readonly Quaternion[] d = new Quaternion[N];
        public Vector3 hips;                         // hips position, character space
        public readonly Vector3 hipsBind;
        public readonly float upperArm, foreArm, thigh, shin, ankleH, shoulderH, height;
        public bool Valid { get; }

        struct Finger { public Transform t; public Quaternion bind; public int side, joint; public bool thumb; }
        readonly List<Finger> fingers = new List<Finger>();

        public BodyRig(Transform root, Transform model)
        {
            this.root = root;
            var all = model.GetComponentsInChildren<Transform>(true);
            var map = new Dictionary<string, Transform>();
            foreach (var x in all)
            {
                int c = x.name.LastIndexOf(':');
                map[c >= 0 ? x.name.Substring(c + 1) : x.name] = x;
            }
            Valid = true;
            for (int i = 0; i < N; i++)
            {
                if (!map.TryGetValue(Names[i], out t[i])) { Valid = false; Debug.LogWarning("BodyRig: missing bone " + Names[i] + " in " + model.name); return; }
                bind[i] = Quaternion.Inverse(root.rotation) * t[i].rotation;
                d[i] = Quaternion.identity;
            }
            hipsBind = hips = root.InverseTransformPoint(t[0].position);
            upperArm = Vector3.Distance(P(B.LArm), P(B.LForeArm));
            foreArm = Vector3.Distance(P(B.LForeArm), P(B.LHand));
            thigh = Vector3.Distance(P(B.LUpLeg), P(B.LLeg));
            shin = Vector3.Distance(P(B.LLeg), P(B.LFoot));
            ankleH = root.InverseTransformPoint(P(B.LFoot)).y;
            shoulderH = root.InverseTransformPoint(P(B.LArm)).y;
            height = root.InverseTransformPoint(P(B.Head)).y + 0.12f;
            foreach (var side in new[] { 0, 1 })
            {
                var hand = t[side == 0 ? (int)B.LHand : (int)B.RHand];
                foreach (Transform f in hand)
                {
                    bool thumb = f.name.Contains("Thumb");
                    int j = 0;
                    for (var x = f; x != null; x = x.childCount > 0 ? x.GetChild(0) : null, j++)
                        fingers.Add(new Finger { t = x, bind = Quaternion.Inverse(root.rotation) * x.rotation, side = side, joint = j, thumb = thumb });
                }
            }
        }

        public Vector3 P(B b) => t[(int)b].position;
        public Transform this[B b] => t[(int)b];

        public void ResetPose()
        {
            for (int i = 0; i < N; i++) d[i] = Quaternion.identity;
            hips = hipsBind;
        }

        /// <summary>writes the FK pose to the bones</summary>
        public void Apply()
        {
            var rr = root.rotation;
            for (int i = 0; i < N; i++)
            {
                acc[i] = (Parent[i] < 0 ? Quaternion.identity : acc[Parent[i]]) * d[i];
                t[i].rotation = rr * acc[i] * bind[i];
            }
            t[0].position = root.TransformPoint(hips);
        }

        /// <summary>current rotation of a bone's frame in world space, expressed so that char axes map onto it</summary>
        public Quaternion Frame(B b) => t[(int)b].rotation * Quaternion.Inverse(bind[(int)b]);

        // ------------------------------------------------------------------ IK
        /// <summary>two bone IK (a = upper, b = middle, c = end). hint = where the middle joint should point.</summary>
        public static void TwoBone(Transform a, Transform b, Transform c, Vector3 target, Vector3 hint, float w)
        {
            if (w <= 0.001f) return;
            Vector3 pa = a.position, pb = b.position, pc = c.position;
            target = Vector3.Lerp(pc, target, w);
            float lab = (pb - pa).magnitude, lcb = (pc - pb).magnitude;
            float lat = Mathf.Clamp((target - pa).magnitude, 0.01f, lab + lcb - 0.002f);
            float ac_ab_0 = Ang((pc - pa).normalized, (pb - pa).normalized);
            float ba_bc_0 = Ang((pa - pb).normalized, (pc - pb).normalized);
            float ac_at_0 = Ang((pc - pa).normalized, (target - pa).normalized);
            float ac_ab_1 = Mathf.Acos(Mathf.Clamp((lcb * lcb - lab * lab - lat * lat) / (-2f * lab * lat), -1f, 1f));
            float ba_bc_1 = Mathf.Acos(Mathf.Clamp((lat * lat - lab * lab - lcb * lcb) / (-2f * lab * lcb), -1f, 1f));
            Vector3 axis0 = Vector3.Cross(pc - pa, hint - pa);
            if (axis0.sqrMagnitude < 1e-8f) axis0 = Vector3.Cross(pc - pa, pb - pa);
            axis0.Normalize();
            Vector3 axis1 = Vector3.Cross(pc - pa, target - pa);
            Quaternion aG = a.rotation, bG = b.rotation;
            a.localRotation = a.localRotation * Quaternion.AngleAxis((ac_ab_1 - ac_ab_0) * Mathf.Rad2Deg, Quaternion.Inverse(aG) * axis0);
            b.localRotation = b.localRotation * Quaternion.AngleAxis((ba_bc_1 - ba_bc_0) * Mathf.Rad2Deg, Quaternion.Inverse(bG) * axis0);
            if (axis1.sqrMagnitude > 1e-10f)
                a.localRotation = a.localRotation * Quaternion.AngleAxis(ac_at_0 * Mathf.Rad2Deg, Quaternion.Inverse(aG) * axis1.normalized);
        }
        static float Ang(Vector3 x, Vector3 y) => Mathf.Acos(Mathf.Clamp(Vector3.Dot(x, y), -1f, 1f));

        public void ArmIK(bool left, Vector3 target, Vector3 hint, float w, Quaternion? handRotChar = null)
        {
            var a = left ? B.LArm : B.RArm;
            TwoBone(t[(int)a], t[(int)a + 1], t[(int)a + 2], target, hint, w);
            if (handRotChar.HasValue && w > 0.001f)
            {
                var h = t[(int)a + 2];
                var want = root.rotation * handRotChar.Value * bind[(int)a + 2];
                h.rotation = Quaternion.Slerp(h.rotation, want, w);
            }
        }

        public void LegIK(bool left, Vector3 target, Vector3 hint, float w)
        {
            var a = left ? B.LUpLeg : B.RUpLeg;
            var footRot = t[(int)a + 2].rotation;
            TwoBone(t[(int)a], t[(int)a + 1], t[(int)a + 2], target, hint, w);
            // keep the foot flat: the foot's own rotation relative to the character
            t[(int)a + 2].rotation = Quaternion.Slerp(t[(int)a + 2].rotation, root.rotation * Quaternion.Euler(4f, 0, 0) * bind[(int)a + 2], w);
        }

        /// <summary>curls the fingers (0 = flat, 1 = loose fist) around the palm, after the hands got their final rotation</summary>
        public void CurlFingers(float left, float right)
        {
            var rr = root.rotation; var inv = Quaternion.Inverse(rr);
            Quaternion accL = inv * t[(int)B.LHand].rotation * Quaternion.Inverse(bind[(int)B.LHand]);
            Quaternion accR = inv * t[(int)B.RHand].rotation * Quaternion.Inverse(bind[(int)B.RHand]);
            Quaternion cur = Quaternion.identity;
            foreach (var f in fingers)
            {
                float amt = f.side == 0 ? left : right;
                if (f.joint == 0) cur = f.side == 0 ? accL : accR;
                float deg = (f.thumb ? 12f : (f.joint == 0 ? 22f : 34f)) * amt;
                // fingers point along -x (left) / +x (right) in the T-pose, palms down: curl = roll towards -y
                var q = f.thumb ? Quaternion.Euler(0f, f.side == 0 ? deg : -deg, 0f) : Quaternion.Euler(0f, 0f, f.side == 0 ? deg : -deg);
                cur = cur * q;
                f.t.rotation = rr * cur * f.bind;
            }
        }

        // ------------------------------------------------------------------ pose helpers (character axes)
        public static Quaternion Pitch(float deg) => Quaternion.Euler(-deg, 0f, 0f);        // + = swing a down-pointing limb forward
        public static Quaternion Lean(float deg) => Quaternion.Euler(deg, 0f, 0f);          // + = bend the torso forward
        public static Quaternion Yaw(float deg) => Quaternion.Euler(0f, deg, 0f);
        public static Quaternion Roll(float deg) => Quaternion.Euler(0f, 0f, deg);
        public void Set(B b, Quaternion q) => d[(int)b] = q;
        public void Mul(B b, Quaternion q) => d[(int)b] = d[(int)b] * q;
    }
}
