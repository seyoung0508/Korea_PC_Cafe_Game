using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using UnityEngine.AI;

namespace AlbaPC
{
    /// <summary>Spawns customers outside the main door and sends them to clean seats.</summary>
    public class CustomerManager : MonoBehaviour
    {
        public GameObject[] characterPrefabs;
        public NavMeshData navMesh;
        public Transform spawnPoint, doorPoint, exitPoint;
        public Transform kiosk;
        public Vector3 kioskStand, kioskTouch;
        public Quaternion kioskFacing = Quaternion.identity;

        [Header("Flow")]
        public Vector2 arrivalInterval = new Vector2(7f, 16f);
        public Vector2 sessionSeconds = new Vector2(70f, 200f);
        public int seatedAtStart = 10;
        public int maxCustomers = 45;
        [Range(0, 1)] public float kioskChance = 0.8f;

        readonly List<Customer> customers = new List<Customer>();
        NavMeshDataInstance navInstance;
        float nextArrival;
        int counter;
        System.Random rng = new System.Random(1234);

        void OnEnable() { if (navMesh && !navInstance.valid) navInstance = NavMesh.AddNavMeshData(navMesh); }
        void OnDisable() { if (navInstance.valid) navInstance.Remove(); }

        void Start()
        {
            foreach (var s in Seat.All) s.Clean();
            var free = FreeSeats().OrderBy(_ => rng.Next()).Take(seatedAtStart).ToList();
            foreach (var s in free)
            {
                var c = Spawn();
                if (c) c.StartSeated(s, exitPoint.position, Rand(sessionSeconds) * Rand(0.3f, 1f));
            }
            nextArrival = 2f;
        }

        void Update()
        {
            nextArrival -= Time.deltaTime;
            if (nextArrival <= 0f)
            {
                nextArrival = Rand(arrivalInterval);
                if (customers.Count < maxCustomers) SendNewCustomer();
            }
            for (int i = customers.Count - 1; i >= 0; i--)
                if (customers[i] == null || customers[i].Done)
                {
                    if (customers[i]) Destroy(customers[i].gameObject);
                    customers.RemoveAt(i);
                }
        }

        public IEnumerable<Seat> FreeSeats() => Seat.All.Where(s => s.State == SeatState.Clean && !s.Reserved);

        public Customer SendNewCustomer()
        {
            var seats = FreeSeats().ToList();
            if (seats.Count == 0) return null;
            var seat = seats[rng.Next(seats.Count)];
            var c = Spawn();
            if (!c) return null;
            bool useKiosk = rng.NextDouble() < kioskChance && kiosk;
            c.StartVisit(seat, spawnPoint.position, doorPoint.position, useKiosk ? kioskStand : (Vector3?)null, kioskFacing,
                         exitPoint.position, Rand(sessionSeconds));
            return c;
        }

        public Customer Spawn(int prefabIndex = -1)
        {
            if (characterPrefabs == null || characterPrefabs.Length == 0) return null;
            int i = prefabIndex >= 0 ? prefabIndex : rng.Next(characterPrefabs.Length);
            var root = new GameObject("Customer_" + (++counter) + "_" + characterPrefabs[i].name);
            root.transform.SetParent(transform, false);
            root.transform.position = spawnPoint ? spawnPoint.position : Vector3.zero;
            var model = Instantiate(characterPrefabs[i], root.transform, false);
            model.name = characterPrefabs[i].name;
            foreach (var r in model.GetComponentsInChildren<SkinnedMeshRenderer>())
            {
                r.updateWhenOffscreen = false;
                r.lightProbeUsage = UnityEngine.Rendering.LightProbeUsage.BlendProbes;
            }
            var c = root.AddComponent<Customer>();
            c.Init(this, model.transform, rng.Next());
            customers.Add(c);
            return c;
        }

        float Rand(Vector2 r) => Rand(r.x, r.y);
        float Rand(float a, float b) => a + (float)rng.NextDouble() * (b - a);
    }
}
