# Security Findings Entry

Read at pfq's **Security and Park** step when `securityEntry.needed` is true and
`securityEntry.exists` is false.

Write the `plan/` entry with the body on stdin, never through a temp file:

```bash
"<plugin-root>/bin/cfq" note plan "<repo-root>" "security-findings" - <<'EOF'
…
EOF
```

The body holds the counts per severity and the fixable advisories, and ends in one of two ways.
When a phase of this batch names every fixable critical and high advisory, the body names that
phase and says the entry can be closed once it lands, with no sentence saying a decision is open.
Otherwise the body says a decision is still open.
