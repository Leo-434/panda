/**
 * Generate a fresh thread id for "+ New chat".
 *
 * Uses ``crypto.randomUUID`` (available in every modern browser and
 * in Node ≥19). We strip the hyphens to keep ids visually consistent
 * with the backend's ``Session._new_thread_id`` (which uses
 * ``uuid.uuid4().hex``).
 *
 * The id only has to be unique among the user's current SqliteSaver;
 * a UUID4 is overkill but trivial and removes any sequence-collision
 * risk if a user opens many tabs.
 */

export function generateThreadId(): string {
  // ``crypto.randomUUID()`` lives on the global ``crypto`` in
  // browsers; ``globalThis.crypto`` works under Vitest's jsdom env
  // and Node's test runners too.
  return globalThis.crypto.randomUUID().replace(/-/g, "");
}
