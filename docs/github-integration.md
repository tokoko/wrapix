# GitHub Integration

Wrapix can mint short-lived, scoped GitHub tokens for your sandboxed environment. Instead of exposing your personal credentials or long-lived PATs, wrapix creates a GitHub App installation token that:

- Expires in 1 hour
- Only has the permissions you specify
- Can be restricted to specific repositories
- Is minted fresh each session

The private key never enters the sandbox. Even if the agent exfiltrates the token, it expires and has limited scope.

## Setup

### 1. Create a GitHub App

1. Go to **GitHub Settings > Developer settings > GitHub Apps > New GitHub App**
2. Fill in:
   - **App name**: anything (e.g. `wrapix-dev`)
   - **Homepage URL**: `https://example.com` (required but unused)
   - **Webhook**: uncheck "Active" (not needed)
3. Under **Permissions**, grant only what your agent needs:
   - `Contents: Read & write` — clone, commit, push
   - `Pull requests: Read & write` — create/update PRs (optional)
   - `Issues: Read & write` — manage issues (optional)
   - `Metadata: Read-only` — always included automatically
4. Under **Where can this GitHub App be installed?**, select "Only on this account"
5. Click **Create GitHub App**
6. Note the **App ID** shown on the app's settings page

### 2. Generate a private key

1. On the app's settings page, scroll to **Private keys**
2. Click **Generate a private key**
3. A `.pem` file will be downloaded
4. Move it to a secure location:
   ```bash
   mkdir -p ~/.wrapix
   mv ~/Downloads/<your-app-name>.*.private-key.pem ~/.wrapix/github-app-key.pem
   chmod 600 ~/.wrapix/github-app-key.pem
   ```

### 3. Install the app on your repositories

1. Go to **GitHub Settings > Developer settings > GitHub Apps**
2. Click **Edit** on your app, then **Install App** in the sidebar
3. Click **Install** on your account
4. Choose either:
   - **All repositories** — the token can access any repo you own
   - **Only select repositories** — pick specific repos
5. Click **Install**
6. Note the **Installation ID** from the URL: `https://github.com/settings/installations/XXXXX`

### 4. Configure wrapix.toml

Add a `[git]` section:

```toml
[git]
app-id = 12345                           # from step 1
installation-id = 67890                  # from step 3
private-key = "~/.wrapix/github-app-key.pem"
permissions = { contents = "write" }
```

#### Permission options

Only request what you need. Available permissions:

| Permission | Value | Use case |
|---|---|---|
| `contents` | `"read"` or `"write"` | Clone, fetch, commit, push |
| `pull_requests` | `"read"` or `"write"` | Create/update PRs |
| `issues` | `"read"` or `"write"` | Create/update issues |
| `actions` | `"read"` or `"write"` | Trigger/view CI workflows |
| `metadata` | `"read"` | Always included |

The permissions you request in `wrapix.toml` must be a subset of what the app was granted in step 1. If you request more than the app has, token minting will fail.

#### Restricting to specific repos

If your app is installed on all repositories but you want to limit a specific wrapix session:

```toml
[git]
app-id = 12345
installation-id = 67890
private-key = "~/.wrapix/github-app-key.pem"
permissions = { contents = "write" }
repositories = ["my-app", "shared-lib"]   # repo names, not full paths
```

## How it works

When you run `wrapix shell` or `wrapix run`:

1. Wrapix reads the private key from the host (outside the sandbox)
2. Signs a JWT and exchanges it for a 1-hour installation token via the GitHub API
3. Injects the token into the sandbox as `GITHUB_TOKEN` and `GH_TOKEN`
4. Configures a git credential helper so `git clone/push` works automatically
5. The private key is never mounted inside the sandbox

Inside the sandbox:

```bash
# These all work automatically:
git clone https://github.com/yourorg/your-repo
git push origin main
gh pr create --title "my PR"

# The private key is not accessible:
cat ~/.wrapix/github-app-key.pem
# No such file or directory
```

## Updating app permissions

If you need to add permissions later (e.g. `pull_requests: write`):

1. Go to **GitHub Settings > Developer settings > GitHub Apps > your app > Permissions**
2. Add the new permission
3. If the app is installed on an organization, the org admin may need to approve the change
4. Update `permissions` in `wrapix.toml`

## Troubleshooting

**"HTTP Error 422: Unprocessable Entity"**
You're requesting permissions the app doesn't have. Check that `permissions` in `wrapix.toml` is a subset of what the app was granted in GitHub settings.

**"HTTP Error 401: Unauthorized"**
The private key doesn't match the app, or the JWT has expired. Regenerate the key in GitHub settings and update `~/.wrapix/github-app-key.pem`.

**"Repository not found" when cloning**
The app isn't installed on that repository. Go to GitHub Settings > Developer settings > GitHub Apps > Install App and add the repo.

**Token expires mid-session**
Installation tokens last 1 hour. For long sessions, exit and re-enter wrapix to mint a fresh token. A future version of wrapix may support automatic token refresh.
