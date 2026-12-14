using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace AlbaPC.EditorTools
{
    /// <summary>
    /// Batch helper: renders AlbaPC_Map from the same viewpoints as the Blender preview cameras
    /// (CamCenter / CamHall / CamLobby, converted to Unity space) so the two can be compared side by side.
    /// Batch: -executeMethod AlbaPC.EditorTools.AlbaMapShot.ShotBatch  (env ALBA_SHOT_DIR = output folder)
    /// </summary>
    public static class AlbaMapShot
    {
        static readonly (string name, Vector3 pos, Vector3 fwd, Vector3 up)[] Views =
        {
            ("CamCenter", new Vector3(-4.75f, 1.7f, -16.75f), new Vector3(-0.905f, -0.109f, -0.412f), new Vector3(-0.099f, 0.994f, -0.045f)),
            ("CamHall",   new Vector3(-13.2f, 1.65f, -0.45f), new Vector3(-0.202f, -0.051f, -0.978f), new Vector3(-0.01f, 0.999f, -0.05f)),
            ("CamLobby",  new Vector3(-0.55f, 1.65f, -11.3f), new Vector3(-0.995f, -0.069f, 0.074f), new Vector3(-0.069f, 0.998f, 0.005f)),
        };

        public static void ShotBatch()
        {
            string outDir = System.Environment.GetEnvironmentVariable("ALBA_SHOT_DIR");
            if (string.IsNullOrEmpty(outDir)) outDir = "Temp";
            EditorSceneManager.OpenScene("Assets/Scenes/AlbaPC_Map.unity");
            var cam = Camera.main;
            cam.transform.SetParent(null);
            cam.fieldOfView = 68f;
            foreach (var v in Views)
            {
                cam.transform.SetPositionAndRotation(v.pos, Quaternion.LookRotation(v.fwd, v.up));
                Save(cam, Path.Combine(outDir, $"unity_{v.name}.png"), 1600, 1200);
            }
            EditorApplication.Exit(0);
        }

        static void Save(Camera cam, string path, int w, int h)
        {
            var rt = new RenderTexture(w, h, 24, RenderTextureFormat.ARGB32) { antiAliasing = 1 };
            cam.targetTexture = rt; cam.Render();
            RenderTexture.active = rt;
            var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
            tex.ReadPixels(new Rect(0, 0, w, h), 0, 0); tex.Apply();
            File.WriteAllBytes(path, tex.EncodeToPNG());
            cam.targetTexture = null; RenderTexture.active = null;
            Object.DestroyImmediate(rt); Object.DestroyImmediate(tex);
        }
    }
}
