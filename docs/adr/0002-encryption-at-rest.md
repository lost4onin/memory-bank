# 2. Encryption at rest with a key per user, not end-to-end

Status: accepted, 2026-12-01

Answers and photos are sealed with AES-GCM under a key derived per user (HKDF) from
`ENCRYPTION_MASTER_KEY`. Each envelope is `version | key_id | nonce | ciphertext`.

Why: a database leak alone reveals nothing, and search over one's own answers still works on the server.
Cost: the server decrypts to serve pages, so whoever runs it could read answers. The landing and
privacy pages say this plainly, and no copy may claim otherwise. Losing the master key loses every answer.
