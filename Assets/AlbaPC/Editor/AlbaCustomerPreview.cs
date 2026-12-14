using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.AI;
using UnityEngine.Rendering.Universal;

namespace AlbaPC.EditorTools
{
    /// <summary>
    /// Renders still frames of the customer behaviour without entering play mode (batch friendly):
    /// -executeMethod AlbaPC.EditorTools.AlbaCustomerPreview.Batch   (env ALBA_SHOT_DIR, ALBA_SEAT, ALBA_CHAR)
    /// </summary>
    public static class AlbaCustomerPreview
    {
        const float Dt = 1f / 30f;

        public static void Batch()
        {
            try { Run(); }
            catch (System.Exception e) { Debug.LogError("AlbaPC preview: " + e); }
            EditorApplication.Exit(0);
        }

        [MenuItem("AlbaPC/Render Customer Preview")]
        public static void Run()
        {
            string outDir = System.Environment.GetEnvironmentVariable("ALBA_SHOT_DIR") ?? "Temp/alba_shots";
            Directory.CreateDirectory(outDir);
            EditorSceneManager.OpenScene("Assets/Scenes/AlbaPC_Map.unity");
            var mgr = Object.FindFirstObjectByType<CustomerManager>();
            var inst = NavMesh.AddNavMeshData(mgr.navMesh);
            Seat.All.Clear(); Seat.All.AddRange(Object.FindObjectsByType<Seat>(FindObjectsSortMode.InstanceID));
            foreach (var s in Seat.All) s.Clean();

            var cam = Camera.main;
            cam.transform.SetParent(null);
            cam.fieldOfView = 55f;
            var player = GameObject.Find("Player"); if (player) player.SetActive(false);

            string seatName = System.Environment.GetEnvironmentVariable("ALBA_SEAT") ?? "seat.060";
            var seat = Seat.All.FirstOrDefault(s => s.name == seatName) ?? Seat.All[Seat.All.Count / 2];
            int charIdx = int.TryParse(System.Environment.GetEnvironmentVariable("ALBA_CHAR"), out var ci) ? ci : 1;
            Debug.Log($"AlbaPC preview: seat {seat.name} at {seat.transform.position}, chair {seat.chair?.name}, headset {seat.headset?.name}, char {mgr.characterPrefabs[charIdx].name}");

            Shoot(cam, seat.P(new Vector3(1.5f, 1.6f, 0.9f)), seat.P(Vector3.zero), outDir, "_warmup", 55f);   // first render initialises lighting
            // 1) a lineup of every character standing (checks the rig / materials)
            if (System.Environment.GetEnvironmentVariable("ALBA_NO_LINEUP") == null)
            {
                var list = new List<Customer>();
                var origin = mgr.spawnPoint.position;
                for (int i = 0; i < mgr.characterPrefabs.Length; i++)
                {
                    var c = mgr.Spawn(i);
                    c.transform.position = origin + new Vector3(-1.2f - (i / 10) * 1.4f, 0, -2.0f + (i % 10) * 0.45f);
                    c.transform.rotation = Quaternion.LookRotation(Vector3.right);
                    c.Tick(Dt);
                    list.Add(c);
                }
                Shoot(cam, origin + new Vector3(0.9f, 1.3f, 0f), origin + new Vector3(-1.9f, 0.85f, 0f), outDir, "lineup", 78f);
                foreach (var c in list) Object.DestroyImmediate(c.gameObject);
            }

            // 2) one customer through the whole visit
            {
                var c = mgr.Spawn(charIdx);
                var start = seat.P(new Vector3(2.4f, 0f, 0.4f));
                c.StartVisit(seat, start, seat.P(new Vector3(1.8f, 0f, 0.2f)), null, Quaternion.identity, mgr.exitPoint.position, 6f);
                Vector3 camPos = seat.P(new Vector3(1.75f, 1.55f, 1.45f)), look = seat.P(new Vector3(0.2f, 0.85f, 0.05f));
                Vector3 camSide = seat.P(new Vector3(1.25f, 2.05f, 1.05f)), lookSide = seat.P(new Vector3(0.05f, 0.85f, 0f));
                var plan = new (string phase, float after, string tag, bool side)[] {
                    ("to seat", 0.5f, "01_walk", false), ("pull chair", 0.9f, "02_pull", false), ("pull chair", 1.4f, "02b_pull", false), ("sit down", 2.2f, "03_around", false),
                    ("sit down", 3.4f, "04_sitting_down", true), ("scoot in", 0.8f, "05_scooted", true), ("headset on", 0.7f, "06_grab_headset", true),
                    ("headset on", 1.9f, "07_headset_to_head", true), ("gaming", 2.5f, "08_gaming", true), ("gaming", 3.2f, "08b_gaming_back", false),
                    ("headset off", 1.2f, "09_headset_off", true), ("stand up", 1.2f, "10_stand_up", false), ("leaving", 1.2f, "11_left_dirty", false) };
                int pi = 0; string last = null; float inPhase = 0;
                for (int f = 0; f < 30 * 120 && pi < plan.Length && !c.Done; f++)
                {
                    c.Tick(Dt);
                    foreach (var s in Seat.All) s.Tick(Dt);
                    if (c.Phase != last) { last = c.Phase; inPhase = 0; } else inPhase += Dt;
                    if (c.Phase == plan[pi].phase && inPhase >= plan[pi].after)
                    {
                        var p = plan[pi];
                        {
                            var tr = c.GetComponentsInChildren<Transform>();
                            System.Func<string, string> L = n => { var b = tr.FirstOrDefault(t => t.name == n); return b ? seat.transform.InverseTransformPoint(b.position).ToString("F2") : "-"; };
                            Debug.Log($"SHOT {p.tag} f{f} hips {L("Hips")} lleg {L("LeftLeg")} lfoot {L("LeftFoot")} head {L("Head")} lhand {L("LeftHand")}");
                        }
                        bool pull = p.tag.StartsWith("02");
                        Shoot(cam, pull ? seat.P(new Vector3(1.3f, 1.35f, 1.9f)) : p.side ? camSide : camPos,
                              pull ? seat.P(new Vector3(0.9f, 0.9f, 0f)) : p.side ? lookSide : look, outDir, p.tag, 55f);
                        if (p.tag == "08_gaming")
                            Shoot(cam, seat.P(new Vector3(-0.15f, 1.45f, 0.75f)), c.transform.position + Vector3.up * 1.0f, outDir, "08c_gaming_front", 60f);
                        pi++;
                    }
                }
                Debug.Log("AlbaPC preview: visit ended at phase " + c.Phase + " seat state " + seat.State);
                Object.DestroyImmediate(c.gameObject);
            }

            // 3) the hall with a few customers seated and playing, some seats left dirty
            {
                var rng = new System.Random(5);
                var hallSeats = Seat.All.Where(s => s != seat).OrderBy(s => (s.transform.position - new Vector3(-13.2f, 0, -6f)).sqrMagnitude).Take(24).ToList();
                int k = 0;
                foreach (var s in hallSeats)
                {
                    if (k % 3 == 2) s.MessUp(rng);
                    else if (k % 3 == 0) { var c = mgr.Spawn(k % mgr.characterPrefabs.Length); c.StartSeated(s, mgr.exitPoint.position, 100f); for (int f = 0; f < 20; f++) c.Tick(Dt); }
                    k++;
                }
                Shoot(cam, new Vector3(-13.2f, 1.65f, -0.45f), new Vector3(-13.2f, 1.65f, -0.45f) + new Vector3(-0.202f, -0.12f, -0.978f), outDir, "12_hall", 68f);
            }
            inst.Remove();
            Debug.Log("AlbaPC preview: done -> " + outDir);
        }

        /// <summary>one portrait per character, standing in the lit hall (ALBA_SHOT_DIR)</summary>
        public static void Portraits()
        {
            try
            {
                EditorSceneManager.OpenScene("Assets/Scenes/AlbaPC_Map.unity");
                var mgr = Object.FindFirstObjectByType<CustomerManager>();
                var cam = Camera.main; cam.transform.SetParent(null);
                var player = GameObject.Find("Player"); if (player) player.SetActive(false);
                string dir = System.Environment.GetEnvironmentVariable("ALBA_SHOT_DIR") ?? "Temp";
                var spot = new Vector3(-13.2f, 0f, -3.0f);
                for (int i = 0; i < mgr.characterPrefabs.Length; i++)
                {
                    var c = mgr.Spawn(i);
                    c.transform.position = spot; c.transform.rotation = Quaternion.LookRotation(Vector3.forward);
                    for (int f = 0; f < 3; f++) c.Tick(Dt);
                    var head = c.GetComponentsInChildren<Transform>().First(t => t.name == "Head").position;
                    var look = head + Vector3.up * 0.02f;
                    if (i == 0) Shoot(cam, look + new Vector3(0.3f, 0.04f, 1.0f), look, dir, "_warm", 30f);
                    Shoot(cam, look + new Vector3(0.3f, 0.04f, 1.0f), look, dir, "portrait_" + i.ToString("00") + "_" + mgr.characterPrefabs[i].name, 30f);
                    Object.DestroyImmediate(c.gameObject);
                }
            }
            catch (System.Exception e) { Debug.LogError("PORTRAIT " + e); }
            EditorApplication.Exit(0);
        }

        public static void DebugBatch()
        {
            try
            {
                EditorSceneManager.OpenScene("Assets/Scenes/AlbaPC_Map.unity");
                var mgr = Object.FindFirstObjectByType<CustomerManager>();
                var inst = NavMesh.AddNavMeshData(mgr.navMesh);
                Seat.All.Clear(); Seat.All.AddRange(Object.FindObjectsByType<Seat>(FindObjectsSortMode.InstanceID));
                var seat = Seat.All.First(s => s.name == "seat.060");
                foreach (var n in new[] { "Headset", "Chair", "SeatSet" })
                {
                    var go = AssetDatabase.LoadAssetAtPath<GameObject>($"Assets/AlbaPC/Map/Assets/{n}.fbx");
                    foreach (var mf in go.GetComponentsInChildren<MeshFilter>())
                        Debug.Log($"DBG asset {n}/{mf.name} meshBounds {mf.sharedMesh.bounds} localRot {mf.transform.localEulerAngles} localScale {mf.transform.localScale} rootRot {go.transform.eulerAngles}");
                }
                var hsr = seat.headset.GetComponentInChildren<MeshRenderer>();
                Debug.Log($"DBG headset world bounds {hsr.bounds} seat right {seat.transform.right} fwd {seat.transform.forward}");
                var scr = seat.screenRenderer.GetComponent<MeshFilter>().sharedMesh;
                var tris = scr.GetTriangles(seat.screenSlot); var uv = scr.uv; var vs = scr.vertices;
                var us = tris.Select(i => uv[i]).ToList();
                Debug.Log($"DBG screen tris {tris.Length} uv min {us.Aggregate(Vector2.positiveInfinity, Vector2.Min)} max {us.Aggregate(Vector2.negativeInfinity, Vector2.Max)} uvchannels {scr.uv.Length} sample {string.Join(" ", us.Take(12))}");
                var c = mgr.Spawn(1);
                c.StartVisit(seat, seat.P(new Vector3(2.4f, 0f, 0.4f)), seat.P(new Vector3(1.8f, 0f, 0.2f)), null, Quaternion.identity, mgr.exitPoint.position, 6f);
                string lastPh = null; var bb = c.GetComponentsInChildren<Transform>();
                Transform HB(string n) => bb.First(t => t.name == n || t.name.EndsWith(":" + n));
                for (int f = 0; f < 30 * 40; f++)
                {
                    c.Tick(Dt);
                    if (c.Phase == "pull chair" && f % 5 == 0)
                        Debug.Log($"DBG pull f{f} rhand {HB("RightHand").position:F2} rtarget {seat.ChairPoint(new Vector3(0.42f, 1.12f, 0.17f)):F2} rarm {HB("RightArm").position:F2} lhand {HB("LeftHand").position:F2} target {seat.ChairPoint(new Vector3(0.42f, 1.12f, -0.17f)):F2} larm {HB("LeftArm").position:F2} lfore {HB("LeftForeArm").position:F2}");
                    if (f % 15 == 0 || c.Phase != lastPh)
                        Debug.Log($"DBG f{f} {c.Phase} rootL {seat.transform.InverseTransformPoint(c.transform.position):F2} hipsL {seat.transform.InverseTransformPoint(HB("Hips").position):F2} chairL {seat.ChairLocal:F2} headL {seat.transform.InverseTransformPoint(HB("Head").position):F2}");
                    lastPh = c.Phase;
                    if (c.Phase == "gaming") break;
                }
                for (int f = 0; f < 60; f++) { c.Tick(Dt); seat.Tick(Dt); }
                {
                    var cam0 = Camera.main; cam0.transform.SetParent(null);
                    string dir0 = System.Environment.GetEnvironmentVariable("ALBA_SHOT_DIR") ?? "Temp";
                    Shoot(cam0, seat.P(new Vector3(1.4f, 1.6f, 0.9f)), seat.P(new Vector3(0.1f, 0.8f, 0f)), dir0, "_warm", 55f);
                    Shoot(cam0, seat.P(new Vector3(1.4f, 1.6f, 0.9f)), seat.P(new Vector3(0.1f, 0.8f, 0f)), dir0, "dbg_full_aisle", 55f);
                    Shoot(cam0, seat.P(new Vector3(0.25f, 3.2f, 0.001f)), seat.P(new Vector3(0.25f, 0f, 0f)), dir0, "dbg_top", 50f);
                    Shoot(cam0, seat.P(new Vector3(1.75f, 1.55f, 1.45f)), seat.P(new Vector3(0.2f, 0.85f, 0.05f)), dir0, "dbg_same_as_08b", 55f);
                    Shoot(cam0, seat.P(new Vector3(0.6f, 0.75f, 0.38f)), seat.P(new Vector3(-0.2f, 0.65f, 0f)), dir0, "dbg_full_low", 70f);
                }
                var keep = new HashSet<Transform> { seat.transform, seat.chair, seat.headset, c.transform };
                foreach (var r in Object.FindObjectsByType<Renderer>(FindObjectsSortMode.None))
                {
                    var t = r.transform; bool k = false;
                    for (; t != null; t = t.parent) if (keep.Contains(t)) { k = true; break; }
                    if (!k && r.name != "floor") r.enabled = false;
                }
                var cam = Camera.main; cam.transform.SetParent(null);
                string dir = System.Environment.GetEnvironmentVariable("ALBA_SHOT_DIR") ?? "Temp";
                Shoot(cam, seat.P(new Vector3(0.1f, 0.9f, 2.6f)), seat.P(new Vector3(0.1f, 0.8f, 0f)), dir, "dbg_side", 50f);
                Shoot(cam, seat.P(new Vector3(1.6f, 1.6f, 1.2f)), seat.P(new Vector3(0.1f, 0.9f, 0f)), dir, "dbg_back", 50f);
                Shoot(cam, seat.P(new Vector3(-1.2f, 1.3f, 0.6f)), seat.P(new Vector3(0.2f, 1.0f, 0f)), dir, "dbg_front", 50f);
                var bones = c.GetComponentsInChildren<Transform>();
                Transform B(string n) => bones.First(t => t.name == n || t.name.EndsWith(":" + n));
                Debug.Log($"DBG root {c.transform.position} rot {c.transform.eulerAngles} seat {seat.transform.position} chair {seat.chair.position}");
                Debug.Log($"DBG hips {B("Hips").position} head {B("Head").position} lhand {B("LeftHand").position} kb {seat.P(Seat.KeyboardHand)} rhand {B("RightHand").position} mouse {seat.P(Seat.MouseHand)}");
                Debug.Log($"DBG lfoot {B("LeftFoot").position} lknee {B("LeftLeg").position} larm {B("LeftArm").position} lfore {B("LeftForeArm").position}");
                var smr = c.GetComponentInChildren<SkinnedMeshRenderer>();
                Debug.Log($"DBG smr {smr.name} rootBone {smr.rootBone?.name} bounds {smr.bounds} bones {smr.bones.Length} first {smr.bones[0].name} same={smr.bones.Contains(B("LeftHand"))}");
                Debug.Log($"DBG model children: " + string.Join(",", c.transform.GetChild(0).Cast<Transform>().Select(t => t.name)));
                inst.Remove();
            }
            catch (System.Exception e) { Debug.LogError("DBG " + e); }
            EditorApplication.Exit(0);
        }

        static void Shoot(Camera cam, Vector3 pos, Vector3 target, string dir, string name, float fov)
        {
            cam.transform.position = pos;
            cam.transform.rotation = Quaternion.LookRotation(target - pos, Vector3.up);
            cam.fieldOfView = fov;
            int w = 1280, h = 960;
            var rt = new RenderTexture(w, h, 24, RenderTextureFormat.ARGB32) { antiAliasing = 4 };
            cam.targetTexture = rt;
            // edit mode has no player loop: make every character re-skin with its current bones for this render
            foreach (var smr in Object.FindObjectsByType<SkinnedMeshRenderer>(FindObjectsInactive.Exclude)) smr.forceMatrixRecalculationPerRender = true;
            cam.Render();
            RenderTexture.active = rt;
            var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
            tex.ReadPixels(new Rect(0, 0, w, h), 0, 0); tex.Apply();
            File.WriteAllBytes(Path.Combine(dir, name + ".png"), tex.EncodeToPNG());
            cam.targetTexture = null; RenderTexture.active = null;
            Object.DestroyImmediate(rt); Object.DestroyImmediate(tex);
        }
    }
}
