# Release checklist

## Review the initial commit

Open PowerShell in this release directory. The citation metadata names Da Yuan
Lin and David E. Bernal Neira. Add verified ORCIDs or affiliations to both
`.zenodo.json` and `CITATION.cff` when needed.

```powershell
python -B scripts/verify_release.py
git status --short
git add -- .
git diff --cached --name-only
git commit -m "Release procmon-bench 0.1.0"
```

If Git requests your identity, set your actual name and chosen commit email
with `git config --local user.name "Your Name"` and
`git config --local user.email "your-email@example.org"`. GitHub's no-reply
address is suitable if configured for your account.

Create an empty public GitHub repository named `procmon-bench`. Replace
`YOUR_GITHUB_OWNER` with your account or organization. Run the following in
this release directory.

```powershell
git remote add origin https://github.com/YOUR_GITHUB_OWNER/procmon-bench.git
git remote -v
git push -u origin main
```

If the remote is already configured, use
`git remote set-url origin https://github.com/YOUR_GITHUB_OWNER/procmon-bench.git`
after confirming the destination. Check GitHub's Files tab after the push.
The release archive should contain the same allowlisted text files reported
by the verifier. Use the published publisher and dataset links to obtain
source material.

## Archive version 0.1.0 in Zenodo

1. Sign in to Zenodo and link the GitHub account under your account settings.
   Open the GitHub integration tab, select **Sync now**, and enable
   **procmon-bench**. If an organization owns it, ensure the connected account
   has the authority required to configure the integration.
   [Enable the repository](https://help.zenodo.org/docs/github/enable-repository/).
2. Ensure the enabling step is complete before making the GitHub release.
   On GitHub, open **Releases → Draft a new release**, select or create
   `v0.1.0` on the reviewed commit, enter the release notes, and select
   **Publish release**. A Git tag alone is insufficient. Zenodo uses
   `.zenodo.json` when both metadata files are present, and GitHub displays
   `CITATION.cff` independently.
   [Archive a release](https://help.zenodo.org/docs/vcs/archive-software/vcs-upload/) ·
   [Zenodo metadata precedence](https://help.zenodo.org/docs/github/describe-software/).
3. In Zenodo's integration page, wait for that release to be processed. Open
   its record and confirm the version, creators, license, linked repository,
   files and DOI. Make a journal reference to the version-specific DOI for
   `v0.1.0`. If Zenodo also displays an all-versions DOI, use that one when
   referring to the evolving project.
   [Find the archived version](https://help.zenodo.org/docs/vcs/archive-software/vcs-upload/).
4. Add the real GitHub URL and resolved version DOI to the manuscript's Data
   and Code Availability section. Update the citation files on the development
   branch if desired. The archived release is a snapshot of the tagged commit.
   Make a new version for subsequent archived file changes.
   [Manage versions](https://help.zenodo.org/docs/deposit/manage-versions/).

If you need a DOI before creating the GitHub release, the separate manual
Zenodo deposit flow can reserve one through **Get a DOI now!**. Use one
archiving route for a particular version to avoid duplicate records.
[Reserve a DOI](https://help.zenodo.org/docs/deposit/describe-records/reserve-doi/).
