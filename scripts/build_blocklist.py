#!/usr/bin/env python3
"""Generate the password blocklist that Keycloak's passwordBlacklist policy reads.

The realm already requires 14 characters, so the passwords worth refusing are the ones that are
long enough to pass the length rule and still predictable: a common word with a common ending, a
word typed twice, a keyboard walk, a number run, and the hospital's own name and product names.
The list is generated, not copied from a breach corpus, so its content is reviewable line by line
and carries no third-party data. Keycloak compares case-insensitively, so every entry is lower case. Entries
shorter than 14 characters are left out because the length rule already refuses them.

    python3 scripts/build_blocklist.py k8s/base/blocklist/hospital-blocklist.txt

Deterministic: the same command always writes the same file. To refuse more, add words to WORDS or
endings to ENDINGS and run it again; kustomize turns the file into a ConfigMap whose name changes
with its content, so Keycloak restarts and reads the new list.
"""
import itertools
import sys

MIN_LENGTH = 14

WORDS = [
    "password", "passw0rd", "welcome", "changeme", "letmein", "qwerty", "qwertyuiop", "administrator",
    "temporary", "hospital", "hospitaliam", "keycloak", "stjudes", "generalhospital", "memorial",
    "clinic", "clinical", "medical", "healthcare", "doctor", "nurse", "physician", "patient",
    "monkey", "dragon", "football", "baseball", "iloveyou", "trustno1", "sunshine", "princess",
    "superman", "starwars", "mustang", "shadow", "master", "abc123", "login", "secret", "summer",
    "winter", "spring", "autumn", "september", "october", "november", "december",
]
ENDINGS = ["", "1", "12", "123", "1234", "12345", "123456", "1234567", "12345678", "123456789",
           "!", "!!", "1!", "123!", "@123", "#1", "2020", "2021", "2022", "2023", "2024", "2025",
           "2026", "2027", "2024!", "2025!", "2026!", "01", "007", "000", "111", "321", "69", "99"]
SEPARATORS = ["", "-", "_", ".", " "]
WALKS = [
    "qwertyuiopasdfghjkl", "asdfghjklzxcvbnm", "1qaz2wsx3edc4rfv", "zaq12wsxcde34rfv", "qazwsxedcrfvtgb",
    "1q2w3e4r5t6y7u8i9o0p", "qwertyuiop1234567890", "abcdefghijklmnop", "abcdefghijklmnopqrstuvwxyz",
    "0123456789012345", "1234567890123456", "12345678901234", "123456789012345", "11111111111111",
    "00000000000000", "aaaaaaaaaaaaaa", "password123456789", "passwordpassword", "passwordpassword1",
    "letmeinletmein", "welcomewelcome", "changemechangeme", "qwertyqwertyqwerty",
]


def entries():
    out = set(WALKS)
    for word in WORDS:
        for sep, end in itertools.product(SEPARATORS, ENDINGS):
            out.add(word + sep + end)
        for sep in SEPARATORS:
            out.add(word + sep + word)
    for a, b in itertools.permutations(["hospital", "welcome", "password", "changeme", "temporary", "keycloak"], 2):
        for sep in SEPARATORS:
            out.add(a + sep + b)
    return sorted(e for e in out if len(e) >= MIN_LENGTH)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    lines = entries()
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote %d entries of %d characters or more to %s" % (len(lines), MIN_LENGTH, sys.argv[1]))


if __name__ == "__main__":
    main()
