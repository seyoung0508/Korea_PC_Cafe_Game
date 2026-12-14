using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace AlbaPC.EditorTools
{
    /// <summary>
    /// Builds Assets/Scenes/AlbaPC_Map.unity from the data written by Tools~/blender/export_unity.py so it matches the
    /// Blender (Cycles) renders: PBR materials rebuilt from Blender values (baked textures for the procedural ones),
    /// every Blender light recreated, baked global illumination, probes and post-processing, plus a first-person player.
    /// Menu: AlbaPC/Build Map Scene (and AlbaPC/Build Map Scene (no light bake)).
    /// Batch: -executeMethod AlbaPC.EditorTools.AlbaMapBuilder.BuildBatch
    /// </summary>
    public static class AlbaMapBuilder
    {
        const string MapDir = "Assets/AlbaPC/Map";
        const string ModelPath = MapDir + "/albapc_room.fbx";
        const string AssetDir = MapDir + "/Assets";
        const string PlacementsPath = MapDir + "/albapc_placements.json";
        const string LightsPath = MapDir + "/albapc_lights.json";
        const string MaterialsPath = MapDir + "/albapc_materials.json";
        const string TexDir = MapDir + "/Textures";
        const string MatDir = "Assets/AlbaPC/Materials";
        const string ScenePath = "Assets/Scenes/AlbaPC_Map.unity";

        // Blender watts -> Unity intensity (calibrated against the Cycles renders)
        public static float SpotScale = 0.11f;
        public static float AreaScale = 0.03f;
        public static float EmissionScale = 1.0f;

        [System.Serializable] class LightData { public string name; public string type; public float[] pos; public float[] fwd; public float[] up; public float[] color; public float energy; public float spot_size; public float spot_blend; public float[] size; }
        [System.Serializable] class LightList { public LightData[] lights; }
        [System.Serializable] class TexData { public string albedo; public string ms; }
        [System.Serializable] class MatData { public string name; public float[] color; public float rough; public float metal; public float trans; public float[] emit; public float estr; public float alpha; public bool screen; public TexData tex; }
        [System.Serializable] class MatList { public MatData[] materials; }
        [System.Serializable] class PlaceData { public string name; public string asset; public float[] pos; public float[] fwd; public float[] up; public float scale; }
        [System.Serializable] class PlaceList { public PlaceData[] placements; }

        public static void BuildBatch()
        {
            bool bake = System.Environment.GetEnvironmentVariable("ALBA_NO_BAKE") != "1";
            Build(bake);
            EditorApplication.Exit(0);
        }

        [MenuItem("AlbaPC/Build Map Scene")]
        public static void BuildMenu() => Build(true);

        [MenuItem("AlbaPC/Build Map Scene (no light bake)")]
        public static void BuildMenuNoBake() => Build(false);

        public static void Build(bool bakeLighting)
        {
            AssetDatabase.Refresh();
            ImportTextures();
            if (AssetDatabase.LoadAssetAtPath<GameObject>(ModelPath) == null) { Debug.LogError("AlbaPC: map model not found at " + ModelPath); return; }
            ConfigureModel(ModelPath);
            if (Directory.Exists(AssetDir))
                foreach (var f in Directory.GetFiles(AssetDir, "*.fbx")) ConfigureModel(f.Replace(Path.DirectorySeparatorChar, '/'));

            var mats = BuildMaterials();
            var charPrefabs = AlbaCustomerSetup.ConfigureCharacters();
            var screenGames = AlbaCustomerSetup.BuildScreens();

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var map = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(ModelPath));
            map.name = "AlbaPC_Map";
            PlaceAssets(map.transform);

            int colliders = 0, missing = 0;
            var screens = new List<Renderer>();
            foreach (var mr in map.GetComponentsInChildren<MeshRenderer>(true))
            {
                var go = mr.gameObject;
                GameObjectUtility.SetStaticEditorFlags(go, StaticEditorFlags.ContributeGI | StaticEditorFlags.BatchingStatic |
                                                           StaticEditorFlags.OccluderStatic | StaticEditorFlags.OccludeeStatic | StaticEditorFlags.ReflectionProbeStatic);
                var sm = mr.sharedMaterials;
                for (int i = 0; i < sm.Length; i++)
                {
                    if (sm[i] == null) continue;
                    string key = sm[i].name;
                    if (key == "RGB" || key == "RGBSoft")
                    {
                        // per-seat RGB colour, deterministic from the placed asset's name
                        var root = mr.transform; while (root.parent != null && root.parent != map.transform && root.parent.name != "PlacedAssets") root = root.parent;
                        uint hsh = 2166136261; foreach (char ch in root.name) hsh = (hsh ^ ch) * 16777619;
                        key += "_" + (hsh % 6);
                    }
                    if (mats.TryGetValue(key, out var m)) { sm[i] = m; if (m.name == "Screen") screens.Add(mr); }
                    else missing++;
                }
                mr.sharedMaterials = sm;
                // tiny props (keys, cans, cups...) take GI from light probes instead of wasting lightmap space
                var size = mr.bounds.size;
                if (Mathf.Max(size.x, size.y, size.z) < 0.3f) mr.receiveGI = ReceiveGI.LightProbes;
                mr.shadowCastingMode = ShadowCastingMode.On;
                // see-through glass must not block or darken the light bake
                if (sm.Length > 0 && sm.All(x => x != null && x.renderQueue >= (int)RenderQueue.Transparent))
                {
                    GameObjectUtility.SetStaticEditorFlags(go, StaticEditorFlags.BatchingStatic);
                    mr.shadowCastingMode = ShadowCastingMode.Off;
                    mr.receiveGI = ReceiveGI.LightProbes;
                }

                var mf = go.GetComponent<MeshFilter>();
                bool passThrough = go.name.StartsWith("mainDoor_glass") || go.name.StartsWith("exitSouth_glass") || go.name.StartsWith("exitNorth_glass");
                if (mf != null && mf.sharedMesh != null && !passThrough && go.GetComponent<Collider>() == null)
                {
                    go.AddComponent<MeshCollider>().sharedMesh = mf.sharedMesh;
                    colliders++;
                }
            }

            // ---- things that move at runtime ----
            var placedRoot = map.transform.Find("PlacedAssets");
            var moving = new List<Transform>();
            foreach (Transform t in placedRoot)
            {
                if (t.name.StartsWith("chair")) { AlbaCustomerSetup.MakeDynamic(t.gameObject, true); moving.Add(t); }
                else if (t.name.StartsWith("headset_")) { AlbaCustomerSetup.MakeDynamic(t.gameObject, false); moving.Add(t); }
            }
            mats.TryGetValue("Screen", out var screenOff);
            int seats = AlbaCustomerSetup.SetupSeats(placedRoot, screenOff, screenGames);

            // automatic sliding main door
            var leaves = map.GetComponentsInChildren<Transform>().Where(t => t.name.StartsWith("mainDoor_glass") || t.name.StartsWith("mainDoor_handle")).ToList();
            var doorCenterR = map.GetComponentsInChildren<Renderer>().Where(r => r.name.StartsWith("mainDoor_glass")).Select(r => r.bounds.center).ToList();
            Vector3 doorC = doorCenterR.Count > 0 ? doorCenterR.Aggregate(Vector3.zero, (a, b) => a + b) / doorCenterR.Count : Vector3.zero;
            var doorGo = new GameObject("MainDoor_Auto"); doorGo.transform.position = doorC;
            var auto = doorGo.AddComponent<AutoDoor>();
            foreach (var l in leaves)
            {
                AlbaCustomerSetup.MakeDynamic(l.gameObject, false);
                moving.Add(l);
                var r = l.GetComponent<Renderer>();
                var c = r ? r.bounds.center : l.position;
                float side = Mathf.Sign(c.z - doorC.z);
                auto.leaves.Add(new AutoDoor.Leaf { t = l, closed = l.position, slide = new Vector3(0, 0, side * 0.86f) });
            }

            var floorR = map.GetComponentsInChildren<Renderer>().FirstOrDefault(r => r.name == "floor");
            float floorY0 = floorR ? floorR.bounds.max.y : 0f;
            var corrWall = CorridorMat("Corridor_Wall", new Color(0.32f, 0.32f, 0.34f), 0.3f);
            var corrFloor = CorridorMat("Corridor_Floor", new Color(0.16f, 0.16f, 0.17f), 0.55f);
            AlbaCustomerSetup.BuildCorridor(new Vector3(doorC.x, floorY0, doorC.z), floorY0, corrWall, corrFloor);

            Bounds all = Encapsulate(map.GetComponentsInChildren<Renderer>().Concat(Object.FindObjectsByType<Renderer>(FindObjectsSortMode.None)).ToArray());
            var lightsRoot = AddLights();
            AddProbes(all);
            AddPostProcessing();
            SetupLighting();

            // player at the main door, facing into the room
            var door = map.GetComponentsInChildren<Renderer>().FirstOrDefault(r => r.name.StartsWith("mainDoor_glass"));
            var floor = map.GetComponentsInChildren<Renderer>().FirstOrDefault(r => r.name == "floor");
            Vector3 doorPos = door ? door.bounds.center : all.center;
            float floorY = floor ? floor.bounds.max.y : all.min.y;
            Vector3 inward = all.center - doorPos; inward.y = 0;
            inward = Mathf.Abs(inward.x) > Mathf.Abs(inward.z) ? new Vector3(Mathf.Sign(inward.x), 0, 0) : new Vector3(0, 0, Mathf.Sign(inward.z));
            Vector3 spawn = new Vector3(doorPos.x, floorY, doorPos.z) + inward * 1.5f;
            CreatePlayer(spawn + Vector3.up * 0.05f, Quaternion.LookRotation(inward, Vector3.up));

            // ---- nav mesh + customer manager ----
            var nav = AlbaCustomerSetup.BakeNavMesh(all, moving, "Assets/AlbaPC/AlbaPC_NavMesh.asset");
            var mgrGo = new GameObject("Customers");
            var mgr = mgrGo.AddComponent<CustomerManager>();
            mgr.characterPrefabs = charPrefabs;
            mgr.navMesh = nav;
            Transform Pt(string n, Vector3 p) { var g = new GameObject(n).transform; g.SetParent(mgrGo.transform); g.position = p; return g; }
            mgr.spawnPoint = Pt("Spawn", new Vector3(doorC.x - inward.x * 5f, floorY, doorC.z));
            mgr.doorPoint = Pt("InsideDoor", new Vector3(doorC.x, floorY, doorC.z) + inward * 1.4f);
            mgr.exitPoint = mgr.spawnPoint;
            var kiosk = placedRoot.Find("kiosk");
            if (kiosk)
            {
                mgr.kiosk = kiosk;
                Vector3 screenDir = kiosk.right; screenDir.y = 0; screenDir.Normalize();
                mgr.kioskStand = kiosk.position + screenDir * 0.5f; mgr.kioskStand.y = floorY;
                mgr.kioskFacing = Quaternion.LookRotation(-screenDir);
                mgr.kioskTouch = kiosk.TransformPoint(new Vector3(0.06f, 1.2f, 0f));
            }

            EditorSceneManager.SaveScene(scene, ScenePath);
            if (bakeLighting)
            {
                Lightmapping.Bake();
                EditorSceneManager.SaveScene(scene, ScenePath);
            }
            var list = EditorBuildSettings.scenes.Where(s => s.path != ScenePath).ToList();
            list.Insert(0, new EditorBuildSettingsScene(ScenePath, true));
            EditorBuildSettings.scenes = list.ToArray();
            AssetDatabase.SaveAssets();
            Debug.Log($"AlbaPC: built {ScenePath} - {colliders} colliders, {mats.Count} materials ({missing} unmatched slots), {screens.Count} screens, {seats} seats, {charPrefabs.Length} characters, baked={bakeLighting}, spawn {spawn}");
        }

        static Material CorridorMat(string name, Color c, float smooth)
        {
            string path = $"{MatDir}/{name}.mat";
            var m = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (m == null) { m = new Material(Shader.Find("Universal Render Pipeline/Lit")); AssetDatabase.CreateAsset(m, path); }
            m.SetColor("_BaseColor", c); m.SetFloat("_Smoothness", smooth);
            EditorUtility.SetDirty(m);
            return m;
        }

        static void ConfigureModel(string path)
        {
            var imp = AssetImporter.GetAtPath(path) as ModelImporter;
            if (imp == null) return;
            imp.globalScale = 1f;
            imp.importCameras = false; imp.importLights = false; imp.importAnimation = false;
            imp.animationType = ModelImporterAnimationType.None;
            imp.addCollider = false;
            imp.generateSecondaryUV = true;            // lightmap UVs
            imp.secondaryUVHardAngle = 88; imp.secondaryUVPackMargin = 8;
            imp.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
            imp.SaveAndReimport();
        }

        static void PlaceAssets(Transform map)
        {
            if (!File.Exists(PlacementsPath)) return;
            var root = new GameObject("PlacedAssets").transform;
            root.SetParent(map, false);
            var data = JsonUtility.FromJson<PlaceList>(File.ReadAllText(PlacementsPath));
            var cache = new Dictionary<string, GameObject>();
            foreach (var p in data.placements)
            {
                if (!cache.TryGetValue(p.asset, out var prefab))
                    cache[p.asset] = prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{AssetDir}/{p.asset}.fbx");
                if (prefab == null) { Debug.LogWarning("AlbaPC: missing asset " + p.asset); continue; }
                var go = (GameObject)PrefabUtility.InstantiatePrefab(prefab, root);
                go.name = p.name;
                go.transform.SetPositionAndRotation(V(p.pos), Quaternion.LookRotation(V(p.fwd), V(p.up)));
                go.transform.localScale = Vector3.one * (p.scale > 0 ? p.scale : 1f);
            }
        }

        // ------------------------------------------------------------------ materials
        static void ImportTextures()
        {
            if (!Directory.Exists(TexDir)) return;
            foreach (var f in Directory.GetFiles(TexDir, "*.png"))
            {
                var ti = AssetImporter.GetAtPath(f.Replace('\\', '/')) as TextureImporter;
                if (ti == null) continue;
                bool linear = f.EndsWith("_ms.png") || f.EndsWith("_rough.png");
                if (ti.sRGBTexture == !linear && ti.maxTextureSize == 4096) continue;
                ti.sRGBTexture = !linear; ti.maxTextureSize = 4096; ti.mipmapEnabled = true; ti.anisoLevel = 8;
                ti.textureCompression = TextureImporterCompression.CompressedHQ;
                ti.SaveAndReimport();
            }
        }

        static Color Lin(float[] c, float a = 1f) => new Color(c[0], c[1], c[2], a).gamma;  // Blender stores linear colours

        static Dictionary<string, Material> BuildMaterials()
        {
            Directory.CreateDirectory(MatDir);
            var res = new Dictionary<string, Material>();
            var data = JsonUtility.FromJson<MatList>(File.ReadAllText(MaterialsPath));
            var lit = Shader.Find("Universal Render Pipeline/Lit");
            foreach (var d in data.materials)
            {
                string path = $"{MatDir}/{d.name}.mat";
                var m = AssetDatabase.LoadAssetAtPath<Material>(path);
                bool isNew = m == null;
                if (isNew) m = new Material(lit);
                m.shader = lit;
                m.name = d.name;
                m.shaderKeywords = new string[0];
                bool glass = d.trans > 0.5f;
                Color baseCol = Lin(d.color);
                m.SetFloat("_Metallic", d.metal);
                m.SetFloat("_Smoothness", Mathf.Clamp01(1f - d.rough));
                m.SetFloat("_EnvironmentReflections", 1); m.SetFloat("_SpecularHighlights", 1);
                if (d.tex != null && !string.IsNullOrEmpty(d.tex.albedo))
                {
                    m.SetTexture("_BaseMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{TexDir}/{d.tex.albedo}"));
                    baseCol = Color.white;
                    var ms = AssetDatabase.LoadAssetAtPath<Texture2D>($"{TexDir}/{d.tex.ms}");
                    if (ms != null)
                    {
                        m.SetTexture("_MetallicGlossMap", ms); m.EnableKeyword("_METALLICSPECGLOSSMAP");
                        m.SetFloat("_Smoothness", 1f); m.SetFloat("_SmoothnessTextureChannel", 0);
                    }
                }
                if (glass)
                {
                    // clear acrylic / smoked glass: transparent, very glossy
                    float a = d.name.Contains("Smoked") ? 0.35f : 0.12f;
                    baseCol = new Color(baseCol.r, baseCol.g, baseCol.b, a);
                    m.SetFloat("_Surface", 1); m.SetFloat("_Blend", 0); m.SetFloat("_ZWrite", 0);
                    m.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha); m.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
                    m.SetFloat("_SrcBlendAlpha", (float)BlendMode.One); m.SetFloat("_DstBlendAlpha", (float)BlendMode.OneMinusSrcAlpha);
                    m.SetFloat("_Smoothness", 0.96f);
                    m.SetOverrideTag("RenderType", "Transparent");
                    m.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
                    m.renderQueue = (int)RenderQueue.Transparent;
                }
                else
                {
                    m.SetFloat("_Surface", 0); m.SetFloat("_ZWrite", 1);
                    m.SetFloat("_SrcBlend", (float)BlendMode.One); m.SetFloat("_DstBlend", (float)BlendMode.Zero);
                    m.SetOverrideTag("RenderType", "Opaque");
                    m.renderQueue = (int)RenderQueue.Geometry;
                }
                m.SetColor("_BaseColor", baseCol);
                if (d.estr > 0f && d.emit != null && (d.emit[0] + d.emit[1] + d.emit[2]) > 0f)
                {
                    Color e = Lin(d.emit) * d.estr * EmissionScale;
                    m.SetColor("_EmissionColor", e);
                    m.EnableKeyword("_EMISSION");
                    m.globalIlluminationFlags = MaterialGlobalIlluminationFlags.BakedEmissive;
                }
                else
                {
                    m.SetColor("_EmissionColor", Color.black);
                    m.globalIlluminationFlags = MaterialGlobalIlluminationFlags.EmissiveIsBlack;
                }
                if (isNew) AssetDatabase.CreateAsset(m, path); else EditorUtility.SetDirty(m);
                res[d.name] = m;
            }
            AssetDatabase.SaveAssets();
            return res;
        }

        // ------------------------------------------------------------------ lights
        static Vector3 V(float[] a) => new Vector3(a[0], a[1], a[2]);

        static Transform AddLights()
        {
            var root = new GameObject("Lights").transform;
            var data = JsonUtility.FromJson<LightList>(File.ReadAllText(LightsPath));
            foreach (var d in data.lights)
            {
                var go = new GameObject(d.name);
                go.transform.SetParent(root);
                go.transform.position = V(d.pos);
                if (d.fwd != null && d.fwd.Length == 3)
                {
                    Vector3 f = V(d.fwd), u = V(d.up);
                    if (Vector3.Cross(f, u).sqrMagnitude < 1e-6f) u = Vector3.forward;
                    go.transform.rotation = Quaternion.LookRotation(f, u);
                }
                var l = go.AddComponent<Light>();
                l.color = new Color(d.color[0], d.color[1], d.color[2]);
                l.shadows = LightShadows.Soft;
                switch (d.type)
                {
                    case "SPOT":
                        l.type = LightType.Spot;
                        l.spotAngle = Mathf.Clamp(d.spot_size, 1f, 179f);
                        l.innerSpotAngle = l.spotAngle * (1f - Mathf.Clamp01(d.spot_blend));
                        l.intensity = d.energy * SpotScale;
                        l.range = 8f;
                        l.lightmapBakeType = LightmapBakeType.Baked;
                        break;
                    case "AREA":
                        l.type = LightType.Rectangle;
                        l.areaSize = d.size != null && d.size.Length == 2 ? new Vector2(d.size[0], d.size[1]) : Vector2.one;
                        l.intensity = d.energy * AreaScale / Mathf.Max(0.25f, l.areaSize.x * l.areaSize.y);
                        l.range = 10f;
                        l.lightmapBakeType = LightmapBakeType.Baked;
                        break;
                    case "SUN":
                        l.type = LightType.Directional;
                        l.intensity = Mathf.Min(0.3f, d.energy * 0.1f);
                        l.lightmapBakeType = LightmapBakeType.Mixed;
                        break;
                    default:
                        l.type = LightType.Point; l.intensity = d.energy * SpotScale; l.range = 8f;
                        l.lightmapBakeType = LightmapBakeType.Baked;
                        break;
                }
            }
            return root;
        }

        // ------------------------------------------------------------------ GI, probes, post
        static void SetupLighting()
        {
            var ls = new LightingSettings { name = "AlbaPC_Lighting" };
            ls.bakedGI = true; ls.realtimeGI = false;
            ls.lightmapper = LightingSettings.Lightmapper.ProgressiveGPU;
            ls.lightmapResolution = 12f; ls.lightmapPadding = 4; ls.lightmapMaxSize = 2048;
            ls.directSampleCount = 32; ls.indirectSampleCount = 256; ls.environmentSampleCount = 64;
            ls.maxBounces = 3; ls.filteringMode = LightingSettings.FilterMode.Auto;
            ls.ao = true; ls.aoMaxDistance = 0.6f; ls.aoExponentIndirect = 1f; ls.aoExponentDirect = 0f;
            ls.directionalityMode = LightmapsMode.CombinedDirectional;
            ls.mixedBakeMode = MixedLightingMode.IndirectOnly;
            ls.compressLightmaps = false;
            string path = "Assets/AlbaPC/AlbaPC_Lighting.lighting";
            AssetDatabase.DeleteAsset(path);
            AssetDatabase.CreateAsset(ls, path);
            Lightmapping.lightingSettings = ls;

            RenderSettings.ambientMode = AmbientMode.Flat;
            RenderSettings.ambientLight = new Color(0.02f, 0.02f, 0.025f);
            RenderSettings.skybox = null;
            RenderSettings.defaultReflectionMode = DefaultReflectionMode.Custom;
            RenderSettings.fog = false;
        }

        static void AddProbes(Bounds all)
        {
            var root = new GameObject("Probes").transform;
            // light probes for moving characters
            var lpg = new GameObject("LightProbes").AddComponent<LightProbeGroup>();
            lpg.transform.SetParent(root);
            var pts = new List<Vector3>();
            for (float x = all.min.x + 0.5f; x < all.max.x; x += 1.5f)
                for (float z = all.min.z + 0.5f; z < all.max.z; z += 1.5f)
                    foreach (float y in new[] { 0.4f, 1.3f, 2.4f })
                        pts.Add(new Vector3(x, y, z));
            lpg.probePositions = pts.ToArray();
            // box reflection probes over the room (3 x 3)
            for (int i = 0; i < 3; i++)
                for (int j = 0; j < 3; j++)
                {
                    var rp = new GameObject($"Reflection_{i}{j}").AddComponent<ReflectionProbe>();
                    rp.transform.SetParent(root);
                    var size = new Vector3(all.size.x / 3f, all.size.y, all.size.z / 3f);
                    rp.transform.position = new Vector3(all.min.x + size.x * (i + 0.5f), all.min.y + 1.4f, all.min.z + size.z * (j + 0.5f));
                    rp.size = size + new Vector3(0.5f, 0, 0.5f);
                    rp.center = new Vector3(0, all.center.y - rp.transform.position.y, 0);
                    rp.boxProjection = true;
                    rp.mode = ReflectionProbeMode.Baked;
                    rp.resolution = 256;
                    rp.intensity = 1f;
                    rp.blendDistance = 1f;
                }
        }

        static void AddPostProcessing()
        {
            string path = "Assets/AlbaPC/AlbaPC_PostProfile.asset";
            AssetDatabase.DeleteAsset(path);
            var profile = ScriptableObject.CreateInstance<VolumeProfile>();
            AssetDatabase.CreateAsset(profile, path);
            var tm = profile.Add<Tonemapping>(true); tm.mode.Override(TonemappingMode.Neutral);
            var bloom = profile.Add<Bloom>(true); bloom.threshold.Override(1.0f); bloom.intensity.Override(0.7f); bloom.scatter.Override(0.65f);
            var ca = profile.Add<ColorAdjustments>(true); ca.postExposure.Override(0.3f); ca.contrast.Override(18f); ca.saturation.Override(5f);
            var vg = profile.Add<Vignette>(true); vg.intensity.Override(0.18f);
            foreach (var c in profile.components) AssetDatabase.AddObjectToAsset(c, profile);
            AssetDatabase.SaveAssets();
            var vol = new GameObject("PostProcess").AddComponent<Volume>();
            vol.isGlobal = true; vol.sharedProfile = profile;
        }

        static Bounds Encapsulate(Renderer[] rs)
        {
            var b = rs[0].bounds;
            foreach (var r in rs) b.Encapsulate(r.bounds);
            return b;
        }

        static void CreatePlayer(Vector3 pos, Quaternion rot)
        {
            var player = new GameObject("Player");
            player.tag = "Player";
            player.transform.SetPositionAndRotation(pos, rot);
            var cc = player.AddComponent<CharacterController>();
            cc.height = 1.7f; cc.radius = 0.25f; cc.center = new Vector3(0, 0.85f, 0); cc.stepOffset = 0.3f; cc.skinWidth = 0.03f;
            var camGo = new GameObject("Main Camera");
            camGo.tag = "MainCamera";
            camGo.transform.SetParent(player.transform, false);
            camGo.transform.localPosition = new Vector3(0, 1.6f, 0);
            var cam = camGo.AddComponent<Camera>();
            cam.nearClipPlane = 0.05f; cam.fieldOfView = 70f; cam.allowHDR = true;
            var acd = camGo.AddComponent<UniversalAdditionalCameraData>();
            acd.renderPostProcessing = true;
            acd.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
            acd.antialiasingQuality = AntialiasingQuality.High;
            camGo.AddComponent<AudioListener>();
            var fpc = player.AddComponent<FirstPersonController>();
            fpc.cameraPivot = camGo.transform;
        }
    }
}
