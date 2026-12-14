using UnityEngine;
using UnityEngine.InputSystem;

namespace AlbaPC
{
    /// <summary>Simple first-person walker: WASD / arrows to move, mouse to look, Shift to run, Space to jump, Esc to free the cursor.</summary>
    [RequireComponent(typeof(CharacterController))]
    public class FirstPersonController : MonoBehaviour
    {
        public Transform cameraPivot;
        public float walkSpeed = 2.2f;
        public float runSpeed = 4.2f;
        public float jumpHeight = 0.6f;
        public float gravity = -15f;
        public float mouseSensitivity = 0.1f;

        CharacterController cc;
        float pitch;
        float vy;

        void Awake()
        {
            cc = GetComponent<CharacterController>();
            if (cameraPivot == null && Camera.main != null) cameraPivot = Camera.main.transform;
        }

        void OnEnable() { LockCursor(true); }

        static void LockCursor(bool on)
        {
            Cursor.lockState = on ? CursorLockMode.Locked : CursorLockMode.None;
            Cursor.visible = !on;
        }

        void Update()
        {
            var kb = Keyboard.current;
            var mouse = Mouse.current;
            if (kb == null) return;

            if (kb.escapeKey.wasPressedThisFrame) LockCursor(false);
            if (mouse != null && mouse.leftButton.wasPressedThisFrame && Cursor.lockState != CursorLockMode.Locked) LockCursor(true);

            if (mouse != null && Cursor.lockState == CursorLockMode.Locked)
            {
                Vector2 d = mouse.delta.ReadValue() * mouseSensitivity;
                transform.Rotate(0f, d.x, 0f);
                pitch = Mathf.Clamp(pitch - d.y, -85f, 85f);
                if (cameraPivot) cameraPivot.localEulerAngles = new Vector3(pitch, 0f, 0f);
            }

            Vector2 m = Vector2.zero;
            if (kb.wKey.isPressed || kb.upArrowKey.isPressed) m.y += 1;
            if (kb.sKey.isPressed || kb.downArrowKey.isPressed) m.y -= 1;
            if (kb.dKey.isPressed || kb.rightArrowKey.isPressed) m.x += 1;
            if (kb.aKey.isPressed || kb.leftArrowKey.isPressed) m.x -= 1;
            m = Vector2.ClampMagnitude(m, 1f);

            float speed = kb.leftShiftKey.isPressed ? runSpeed : walkSpeed;
            Vector3 move = (transform.right * m.x + transform.forward * m.y) * speed;

            if (cc.isGrounded)
            {
                vy = -2f;
                if (kb.spaceKey.wasPressedThisFrame) vy = Mathf.Sqrt(jumpHeight * -2f * gravity);
            }
            vy += gravity * Time.deltaTime;
            move.y = vy;
            cc.Move(move * Time.deltaTime);
        }
    }
}
