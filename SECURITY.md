# Seguridad de multitask-keyboard-led

## Reportar una vulnerabilidad

Si encuentras una vulnerabilidad en esta app (el panel de escritorio de
Python, el firmware del Keybow o los workflows de CI), repórtala de
forma **privada** con [GitHub Private Vulnerability Reporting](https://github.com/JorgeMantinan/multitask-keyboard-led/security/advisories/new):
pestaña **Security** → **Report a vulnerability**.

- **No** abras un issue público para vulnerabilidades.
- Incluye: pasos para reproducir, commit o versión afectada e impacto
  (p. ej. ejecución de código remota, lectura de `secrets.json`,
  corrupción del firmware del teclado).
- Te contesto en cuanto pueda y te mantengo informado hasta que esté
  publicado el arreglo.

Si no puedes usar ese canal, usa el formulario de seguridad del
repositorio en GitHub (Security → Advisories).

## Qué se revisa solo, en cada push y en cada PR

`.github/workflows/security.yml`:

| Job | Qué hace |
|---|---|
| **Secret scanning (Gitleaks)** | busca secretos en el historial completo |
| **SAST (CodeQL)** | análisis estático de `python` y de los workflows de Actions |
| **SCA + SBOM + Trivy** | vulnerabilidades en dependencias (`pip-audit`), SBOM CycloneDX como artefacto, y vulns/secretos/misconfig con Trivy |
| **Dependency Review** | solo en PRs: bloquea introducir dependencias con severidad alta |

`.github/workflows/scorecard.yml` publica el **OpenSSF Scorecard** en la
pestaña **Security** del repositorio.

Además están activos en el repo:

- **Dependabot**: alertas de seguridad + actualizaciones automáticas, y
  PRs semanales agrupados para `pip` y `github-actions`.
- **Secret scanning nativo de GitHub** con **push protection** (bloquea
  en el push cualquier secreto conocido).
- **Dependency graph** (alimenta el Dependency Review).

Todas las acciones de los workflows están **fijadas por SHA** (nada de
`@v4` movible) para que un tag secuestrado no cambie el código que se
ejecuta.
