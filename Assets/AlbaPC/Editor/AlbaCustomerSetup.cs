using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;
using UnityEngine.AI;
using UnityEngine.Rendering;

namespace AlbaPC.EditorTools
{
    /// <summary>Scene pieces for the customer system: characters, seats, screens, entrance corridor, nav mesh, manager.</summary>
    public static class AlbaCustomerSetup
    {
        const string CharDir = "Assets/AlbaPC/Characters";
        const string CharTex = CharDir + "/Textures";
        const string CharMat = CharDir + "/Materials";
        const string ScreenDir = "Assets/AlbaPC/Screens";

        [System.Serializable] class CMat { public string name; public string kind; public string albedo; public string normal; public bool alpha; }
        [System.Serializable] class CChar { public string id; public CMat[] materials; }
        [System.Serializable] class CList { public CChar[] characters; }

        // ------------------------------------------------------------------ characters
        /// <summary>re-import the characters and hand them to the scene's CustomerManager (no map rebuild / bake)</summary>
        public static void RefreshCharactersBatch()
        {
            AssetDatabase.Refresh();
            var scene = UnityEditor.SceneManagement.EditorSceneManager.OpenScene("Assets/Scenes/AlbaPC_Map.unity");
            var prefabs = ConfigureCharacters();
            var mgr = Object.FindFirstObjectByType<AlbaPC.CustomerManager>();
            mgr.characterPrefabs = prefabs;
            EditorUtility.SetDirty(mgr);
            UnityEditor.SceneManagement.EditorSceneManager.SaveScene(scene);
            Debug.Log("AlbaPC: characters refreshed: " + prefabs.Length);
            if (Application.isBatchMode) EditorApplication.Exit(0);
        }

        public static GameObject[] ConfigureCharacters()
        {
            var jsonPath = CharDir + "/characters.json";
            if (!File.Exists(jsonPath)) return new GameObject[0];
            Directory.CreateDirectory(CharMat);
            var data = JsonUtility.FromJson<CList>(File.ReadAllText(jsonPath));
            // textures
            foreach (var f in Directory.GetFiles(CharTex))
            {
                if (f.EndsWith(".meta")) continue;
                var ti = AssetImporter.GetAtPath(f.Replace('\\', '/')) as TextureImporter;
                if (ti == null) continue;
                bool normal = Path.GetFileName(f).ToLower().Contains("normal");
                ti.textureType = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
                ti.alphaIsTransparency = f.EndsWith(".png") && !normal;
                ti.maxTextureSize = 2048; ti.mipmapEnabled = true;
                ti.textureCompression = TextureImporterCompression.CompressedHQ;
                ti.SaveAndReimport();
            }
            var lit = Shader.Find("Universal Render Pipeline/Lit");
            var prefabs = new List<GameObject>();
            foreach (var c in data.characters)
            {
                string fbx = $"{CharDir}/{c.id}.fbx";
                var imp = AssetImporter.GetAtPath(fbx) as ModelImporter;
                if (imp == null) continue;
                imp.globalScale = 1f;
                imp.importCameras = false; imp.importLights = false; imp.importAnimation = false;
                imp.animationType = ModelImporterAnimationType.Generic;
                imp.avatarSetup = ModelImporterAvatarSetup.NoAvatar;
                imp.importBlendShapes = false;
                imp.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
                foreach (var cm in c.materials)
                {
                    var m = CharacterMaterial(cm, lit);
                    imp.AddRemap(new AssetImporter.SourceAssetIdentifier(typeof(Material), cm.name), m);
                }
                imp.SaveAndReimport();
                var go = AssetDatabase.LoadAssetAtPath<GameObject>(fbx);
                if (go) prefabs.Add(go);
            }
            AssetDatabase.SaveAssets();
            return prefabs.ToArray();
        }

        static Material CharacterMaterial(CMat cm, Shader lit)
        {
            string path = $"{CharMat}/{cm.name.Replace('.', '_')}.mat";
            var m = AssetDatabase.LoadAssetAtPath<Material>(path);
            bool isNew = m == null;
            if (isNew) m = new Material(lit);
            m.shader = lit; m.shaderKeywords = new string[0];
            var albedo = string.IsNullOrEmpty(cm.albedo) ? null : AssetDatabase.LoadAssetAtPath<Texture2D>($"{CharTex}/{cm.albedo}");
            m.SetTexture("_BaseMap", albedo);
            m.SetColor("_BaseColor", albedo ? Color.white : new Color(0.35f, 0.35f, 0.36f));
            var nrm = string.IsNullOrEmpty(cm.normal) ? null : AssetDatabase.LoadAssetAtPath<Texture2D>($"{CharTex}/{cm.normal}");
            if (nrm) { m.SetTexture("_BumpMap", nrm); m.EnableKeyword("_NORMALMAP"); m.SetFloat("_BumpScale", 0.6f); }
            float smooth = cm.kind == "eye" ? 0.85f : cm.kind == "hair" ? 0.18f : cm.kind == "body" ? 0.38f : 0.22f;
            m.SetFloat("_Smoothness", smooth); m.SetFloat("_Metallic", 0f);
            m.SetFloat("_Surface", 0); m.SetFloat("_ZWrite", 1);
            if (cm.alpha)
            {
                m.SetFloat("_AlphaClip", 1); m.SetFloat("_Cutoff", cm.kind == "hair" ? 0.45f : 0.3f); m.EnableKeyword("_ALPHATEST_ON");
                m.SetFloat("_Cull", (float)CullMode.Off);
                m.renderQueue = (int)RenderQueue.AlphaTest;
                m.SetOverrideTag("RenderType", "TransparentCutout");
            }
            else
            {
                m.SetFloat("_AlphaClip", 0); m.SetFloat("_Cull", (float)CullMode.Back);
                m.renderQueue = (int)RenderQueue.Geometry;
            }
            m.SetColor("_EmissionColor", Color.black);
            if (isNew) AssetDatabase.CreateAsset(m, path); else EditorUtility.SetDirty(m);
            return m;
        }

        // ------------------------------------------------------------------ monitor screens (original artwork, generated)
        public static Material[] BuildScreens()
        {
            Directory.CreateDirectory(ScreenDir);
            var lit = Shader.Find("Universal Render Pipeline/Lit");
            var mats = new List<Material>();
            for (int k = 0; k < 4; k++)
            {
                string png = $"{ScreenDir}/game_{k}.png";
                File.WriteAllBytes(png, MakeGameImage(k, 512, 288).EncodeToPNG());
                AssetDatabase.ImportAsset(png);
                var ti = (TextureImporter)AssetImporter.GetAtPath(png);
                ti.wrapMode = TextureWrapMode.Clamp; ti.mipmapEnabled = true; ti.SaveAndReimport();
                var tex = AssetDatabase.LoadAssetAtPath<Texture2D>(png);
                string path = $"{ScreenDir}/ScreenGame_{k}.mat";
                var m = AssetDatabase.LoadAssetAtPath<Material>(path);
                bool isNew = m == null; if (isNew) m = new Material(lit);
                m.shader = lit; m.shaderKeywords = new string[0];
                m.SetColor("_BaseColor", Color.black); m.SetFloat("_Smoothness", 0.92f);
                m.SetTexture("_EmissionMap", tex); m.SetColor("_EmissionColor", Color.white * 1.25f); m.EnableKeyword("_EMISSION");
                m.globalIlluminationFlags = MaterialGlobalIlluminationFlags.None;
                if (isNew) AssetDatabase.CreateAsset(m, path); else EditorUtility.SetDirty(m);
                mats.Add(m);
            }
            return mats.ToArray();
        }

        static Texture2D MakeGameImage(int kind, int w, int h)
        {
            var t = new Texture2D(w, h, TextureFormat.RGB24, false);
            var px = new Color[w * h];
            var rnd = new System.Random(77 + kind);
            float N(float x, float y) => Mathf.PerlinNoise(x + kind * 13.1f, y + kind * 7.3f);
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                {
                    float u = x / (float)w, v = y / (float)h; Color c;
                    switch (kind)
                    {
                        case 0: // shooter: sky, hills, ground
                            float hill = 0.45f + 0.08f * N(u * 4, 0.3f);
                            if (v > hill) c = Color.Lerp(new Color(0.55f, 0.72f, 0.95f), new Color(0.18f, 0.35f, 0.75f), (v - hill) / (1 - hill));
                            else c = Color.Lerp(new Color(0.25f, 0.32f, 0.16f), new Color(0.45f, 0.5f, 0.3f), N(u * 18, v * 18) * 0.6f + v);
                            if (v < 0.3f && Mathf.Abs(u - 0.62f) < 0.12f - v * 0.2f) c = Color.Lerp(c, new Color(0.15f, 0.15f, 0.17f), 0.9f);   // weapon
                            break;
                        case 1: // top-down arena
                            c = Color.Lerp(new Color(0.12f, 0.3f, 0.14f), new Color(0.3f, 0.45f, 0.2f), N(u * 9, v * 6));
                            float lane = Mathf.Min(Mathf.Abs(v - u * 0.5625f - 0.0f), Mathf.Abs(v - 0.5f));
                            if (lane < 0.03f) c = Color.Lerp(c, new Color(0.55f, 0.48f, 0.35f), 0.8f);
                            float river = Mathf.Abs(v - (1f - u) * 1.0f);
                            if (river < 0.04f) c = Color.Lerp(c, new Color(0.15f, 0.35f, 0.6f), 0.85f);
                            break;
                        case 2: // racing
                            float horizon = 0.55f;
                            if (v > horizon) c = Color.Lerp(new Color(0.95f, 0.6f, 0.35f), new Color(0.35f, 0.25f, 0.6f), (v - horizon) / (1 - horizon));
                            else
                            {
                                float road = Mathf.Abs(u - 0.5f) / Mathf.Lerp(0.5f, 0.03f, v / horizon);
                                c = road < 1f ? new Color(0.2f, 0.2f, 0.22f) : new Color(0.2f, 0.4f, 0.18f);
                                if (road < 0.06f && Mathf.Repeat(1f / (v + 0.05f), 0.6f) < 0.3f) c = new Color(0.95f, 0.9f, 0.6f);
                                if (road > 0.95f && road < 1.05f) c = new Color(0.9f, 0.15f, 0.15f);
                            }
                            break;
                        default: // fantasy RPG field
                            c = Color.Lerp(new Color(0.2f, 0.16f, 0.32f), new Color(0.55f, 0.35f, 0.6f), v);
                            if (v < 0.4f + 0.1f * N(u * 3, 1)) c = Color.Lerp(new Color(0.1f, 0.25f, 0.2f), new Color(0.2f, 0.45f, 0.3f), N(u * 12, v * 12));
                            break;
                    }
                    px[y * w + x] = c;
                }
            void Rect(float x0, float y0, float x1, float y1, Color c)
            {
                for (int y = (int)(y0 * h); y < (int)(y1 * h); y++)
                    for (int x = (int)(x0 * w); x < (int)(x1 * w); x++)
                        if (x >= 0 && y >= 0 && x < w && y < h) px[y * w + x] = c;
            }
            // HUD: health / mana bars, mini map, ability slots, crosshair
            Rect(0.03f, 0.05f, 0.28f, 0.085f, new Color(0.1f, 0.1f, 0.1f)); Rect(0.035f, 0.055f, 0.21f, 0.08f, new Color(0.85f, 0.15f, 0.15f));
            Rect(0.03f, 0.1f, 0.28f, 0.125f, new Color(0.1f, 0.1f, 0.1f)); Rect(0.035f, 0.104f, 0.17f, 0.121f, new Color(0.2f, 0.45f, 0.95f));
            Rect(0.8f, 0.72f, 0.97f, 0.95f, new Color(0.05f, 0.08f, 0.06f));
            for (int i = 0; i < 6; i++) { float x = 0.82f + (float)rnd.NextDouble() * 0.13f, y = 0.74f + (float)rnd.NextDouble() * 0.19f; Rect(x, y, x + 0.008f, y + 0.014f, i % 2 == 0 ? Color.red : Color.cyan); }
            for (int i = 0; i < 5; i++) Rect(0.36f + i * 0.06f, 0.03f, 0.41f + i * 0.06f, 0.12f, new Color(0.25f + 0.1f * i, 0.2f, 0.45f - 0.05f * i));
            if (kind == 0) { Rect(0.497f, 0.47f, 0.503f, 0.53f, Color.white); Rect(0.485f, 0.497f, 0.515f, 0.503f, Color.white); }
            if (kind == 1) for (int i = 0; i < 14; i++) { float x = (float)rnd.NextDouble(), y = (float)rnd.NextDouble() * 0.8f + 0.15f; Rect(x, y, x + 0.012f, y + 0.02f, i % 2 == 0 ? new Color(0.9f, 0.25f, 0.2f) : new Color(0.25f, 0.6f, 1f)); }
            Rect(0.03f, 0.9f, 0.25f, 0.95f, new Color(0.08f, 0.08f, 0.1f));
            t.SetPixels(px); t.Apply();
            return t;
        }

        // ------------------------------------------------------------------ seats
        public static int SetupSeats(Transform placed, Material screenOff, Material[] games)
        {
            var roots = placed.Cast<Transform>().ToList();
            var chairs = roots.Where(t => t.name.StartsWith("chair")).ToList();
            int n = 0;
            foreach (var s in roots.Where(t => t.name.StartsWith("seat")))
            {
                var seat = s.gameObject.AddComponent<Seat>();
                seat.headset = roots.FirstOrDefault(t => t.name == "headset_" + s.name);
                var anchor = s.TransformPoint(Seat.ChairTucked + new Vector3(0.3f, 0, 0));
                var chair = chairs.OrderBy(c => (c.position - anchor).sqrMagnitude).FirstOrDefault();
                if (chair != null && (chair.position - anchor).magnitude < 1.4f) { seat.chair = chair; chairs.Remove(chair); }
                foreach (var r in s.GetComponentsInChildren<MeshRenderer>())
                {
                    var sm = r.sharedMaterials;
                    for (int i = 0; i < sm.Length; i++)
                        if (sm[i] != null && sm[i].name == "Screen") { seat.screenRenderer = r; seat.screenSlot = i; }
                }
                seat.screenOff = screenOff; seat.screenGames = games;
                seat.RecordHook();
                // clean state: chair pushed in
                if (seat.chair) seat.SetChair(Seat.ChairTucked, 0f);
                n++;
            }
            return n;
        }

        /// <summary>things that move at runtime: no static flags, lit by light probes</summary>
        public static void MakeDynamic(GameObject root, bool keepCollider)
        {
            foreach (var r in root.GetComponentsInChildren<MeshRenderer>(true))
            {
                GameObjectUtility.SetStaticEditorFlags(r.gameObject, 0);
                r.receiveGI = ReceiveGI.LightProbes;
                r.lightProbeUsage = LightProbeUsage.BlendProbes;
                foreach (var c in r.GetComponents<Collider>()) Object.DestroyImmediate(c);
                if (keepCollider)
                {
                    var mf = r.GetComponent<MeshFilter>();
                    var b = r.gameObject.AddComponent<BoxCollider>();
                    if (mf && mf.sharedMesh) { b.center = mf.sharedMesh.bounds.center; b.size = mf.sharedMesh.bounds.size * 0.85f; }
                }
            }
        }

        // ------------------------------------------------------------------ entrance corridor outside the main door
        public static Transform BuildCorridor(Vector3 doorCenter, float floorY, Material wall, Material floor)
        {
            var root = new GameObject("EntranceCorridor").transform;
            // door is on the x = 0 wall, the corridor runs outside along +x
            float x0 = doorCenter.x + 0.08f, x1 = x0 + 6f, z0 = doorCenter.z - 2.6f, z1 = doorCenter.z + 2.6f, hgt = 3.2f;
            void Box(string n, Vector3 c, Vector3 s, Material m)
            {
                var g = GameObject.CreatePrimitive(PrimitiveType.Cube); g.name = n; g.transform.SetParent(root);
                g.transform.position = c; g.transform.localScale = s;
                g.GetComponent<Renderer>().sharedMaterial = m;
                GameObjectUtility.SetStaticEditorFlags(g, StaticEditorFlags.ContributeGI | StaticEditorFlags.BatchingStatic | StaticEditorFlags.ReflectionProbeStatic);
            }
            float cx = (x0 + x1) / 2, cz = (z0 + z1) / 2;
            Box("corr_floor", new Vector3(cx, floorY - 0.05f, cz), new Vector3(x1 - x0, 0.1f, z1 - z0), floor);
            Box("corr_ceiling", new Vector3(cx, floorY + hgt + 0.05f, cz), new Vector3(x1 - x0, 0.1f, z1 - z0), wall);
            Box("corr_wallS", new Vector3(cx, floorY + hgt / 2, z0 - 0.05f), new Vector3(x1 - x0, hgt, 0.1f), wall);
            Box("corr_wallN", new Vector3(cx, floorY + hgt / 2, z1 + 0.05f), new Vector3(x1 - x0, hgt, 0.1f), wall);
            Box("corr_wallE", new Vector3(x1 + 0.05f, floorY + hgt / 2, cz), new Vector3(0.1f, hgt, z1 - z0), wall);
            var lg = new GameObject("corr_light"); lg.transform.SetParent(root);
            lg.transform.position = new Vector3(cx, floorY + hgt - 0.02f, cz);
            lg.transform.rotation = Quaternion.LookRotation(Vector3.down, Vector3.forward);
            var l = lg.AddComponent<Light>(); l.type = LightType.Rectangle; l.areaSize = new Vector2(1.2f, 0.4f);
            l.intensity = 40f; l.areaSize = new Vector2(3.5f, 0.5f); l.color = new Color(1f, 0.95f, 0.88f); l.lightmapBakeType = LightmapBakeType.Baked; l.range = 8;
            // realtime spots so walking customers get direct light in the corridor (area lights are bake-only)
            for (int i = 0; i < 2; i++)
            {
                var sg = new GameObject("corr_spot" + i); sg.transform.SetParent(root);
                sg.transform.position = new Vector3(x0 + 1.5f + i * 3f, floorY + hgt - 0.05f, cz);
                sg.transform.rotation = Quaternion.LookRotation(Vector3.down, Vector3.forward);
                var sl = sg.AddComponent<Light>(); sl.type = LightType.Spot; sl.spotAngle = 110f; sl.innerSpotAngle = 60f;
                sl.intensity = 6f; sl.range = 6f; sl.color = new Color(1f, 0.95f, 0.88f);
                sl.lightmapBakeType = LightmapBakeType.Mixed; sl.shadows = LightShadows.Soft;
            }
            return root;
        }

        // ------------------------------------------------------------------ nav mesh
        public static NavMeshData BakeNavMesh(Bounds bounds, IEnumerable<Transform> ignore, string assetPath)
        {
            var settings = NavMesh.GetSettingsByID(0);
            settings.agentRadius = 0.2f; settings.agentHeight = 1.6f; settings.agentClimb = 0.12f; settings.agentSlope = 30f;
            var markups = ignore.Select(t => new NavMeshBuildMarkup { root = t, ignoreFromBuild = true }).ToList();
            var sources = new List<NavMeshBuildSource>();
            NavMeshBuilder.CollectSources(bounds, ~0, NavMeshCollectGeometry.RenderMeshes, 0, markups, sources);
            var data = NavMeshBuilder.BuildNavMeshData(settings, sources, bounds, Vector3.zero, Quaternion.identity);
            data.name = "AlbaPC_NavMesh";
            AssetDatabase.DeleteAsset(assetPath);
            AssetDatabase.CreateAsset(data, assetPath);
            return data;
        }
    }
}
