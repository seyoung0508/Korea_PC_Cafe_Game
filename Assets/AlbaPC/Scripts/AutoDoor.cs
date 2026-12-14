using System.Collections.Generic;
using UnityEngine;

namespace AlbaPC
{
    /// <summary>Automatic sliding glass door: leaves slide apart when a customer or the player comes close.</summary>
    public class AutoDoor : MonoBehaviour
    {
        [System.Serializable] public class Leaf { public Transform t; public Vector3 closed; public Vector3 slide; }
        public List<Leaf> leaves = new List<Leaf>();
        public float radius = 2.2f, speed = 1.4f;
        float open;

        void Update()
        {
            bool near = false;
            var c = transform.position;
            var cam = Camera.main;
            if (cam && Flat(cam.transform.position - c) < radius) near = true;
            if (!near)
                foreach (var cu in FindObjectsByType<Customer>(FindObjectsSortMode.None))
                    if (Flat(cu.transform.position - c) < radius) { near = true; break; }
            open = Mathf.MoveTowards(open, near ? 1f : 0f, Time.deltaTime * speed);
            float k = open * open * (3f - 2f * open);
            foreach (var l in leaves) if (l.t) l.t.position = l.closed + l.slide * k;
        }

        static float Flat(Vector3 v) { v.y = 0; return v.magnitude; }
    }
}
