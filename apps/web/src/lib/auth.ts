/**
 * Sign-in to the admin pages with Cognito's managed login: Authorization Code + PKCE through
 * oidc-client-ts, with the public web client (no secret).
 *
 * Tokens live in sessionStorage (they survive reloads and full navigations in the tab and go away
 * when it closes). Refreshing goes to the token endpoint (/oauth2/token, grant_type=refresh_token):
 * the refresh token rotates there on every use, and oidc-client-ts stores the new one. It lasts a
 * few days (infra/cognito.tf).
 *
 * Without the PUBLIC_COGNITO_* variables (local development against an API with
 * AUTH_ENABLED=false) there is no sign-in: every function here does nothing.
 */
import { UserManager, WebStorageStateStore, type User } from 'oidc-client-ts';
import {
  PUBLIC_COGNITO_CLIENT_ID,
  PUBLIC_COGNITO_DOMAIN,
  PUBLIC_COGNITO_ISSUER,
} from 'astro:env/client';

export const authEnabled = Boolean(
  PUBLIC_COGNITO_CLIENT_ID && PUBLIC_COGNITO_DOMAIN && PUBLIC_COGNITO_ISSUER,
);

export const CALLBACK_PATH = '/admin/callback';
const DEFAULT_RETURN = '/admin';

/** Refresh a token this many seconds before it expires, so it does not expire in flight. */
const EXPIRY_MARGIN_S = 60;

interface SignInState {
  returnTo: string;
}

let manager: UserManager | undefined;

function cognitoUrl(path: string): string {
  return `https://${PUBLIC_COGNITO_DOMAIN}${path}`;
}

function userManager(): UserManager {
  if (manager) return manager;
  const origin = window.location.origin;
  manager = new UserManager({
    authority: PUBLIC_COGNITO_ISSUER!,
    client_id: PUBLIC_COGNITO_CLIENT_ID!,
    redirect_uri: `${origin}${CALLBACK_PATH}`,
    response_type: 'code',
    scope: 'openid email profile',
    // Fixed metadata: Cognito's discovery document has no end_session_endpoint, and skipping it
    // spares a request (and a CSP entry for cognito-idp).
    metadata: {
      issuer: PUBLIC_COGNITO_ISSUER!,
      authorization_endpoint: cognitoUrl('/oauth2/authorize'),
      token_endpoint: cognitoUrl('/oauth2/token'),
      revocation_endpoint: cognitoUrl('/oauth2/revoke'),
      userinfo_endpoint: cognitoUrl('/oauth2/userInfo'),
    },
    userStore: new WebStorageStateStore({ store: window.sessionStorage }),
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
    // Tokens are refreshed when a request needs one (getAccessToken) or the API answers 401.
    automaticSilentRenew: false,
    loadUserInfo: false,
    revokeTokenTypes: ['refresh_token'],
  });
  return manager;
}

/**
 * A path on this site to come back to after signing in, or the admin home. Anything else (another
 * origin, `//host`, the callback itself) is refused, so the state cannot become an open redirect.
 */
export function safeReturnTo(value: unknown): string {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//')) {
    return DEFAULT_RETURN;
  }
  const url = new URL(value, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname.startsWith(CALLBACK_PATH)) {
    return DEFAULT_RETURN;
  }
  return `${url.pathname}${url.search}${url.hash}`;
}

/** Go to Cognito's sign-in page; back on this page afterwards. Never resolves. */
export async function signIn(): Promise<never> {
  const here = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  const state: SignInState = { returnTo: safeReturnTo(here) };
  await userManager().signinRedirect({ state });
  return new Promise<never>(() => {});
}

function isFresh(user: User): boolean {
  return !user.expired && (user.expires_in ?? 0) > EXPIRY_MARGIN_S;
}

let refreshing: Promise<User | null> | undefined;

/** New tokens from the refresh token (one request at a time), or null if that fails. */
export function refresh(): Promise<User | null> {
  refreshing ??= userManager()
    .signinSilent()
    .catch(async () => {
      await userManager().removeUser();
      return null;
    })
    .finally(() => {
      refreshing = undefined;
    });
  return refreshing;
}

/**
 * A valid access token, refreshed if it is about to expire. With no session (or a refresh that
 * fails) it goes to the sign-in page and never resolves. Null when sign-in is off.
 */
export async function getAccessToken(): Promise<string | null> {
  if (!authEnabled) return null;
  const user = await userManager().getUser();
  if (user && isFresh(user)) return user.access_token;
  if (user?.refresh_token) {
    const renewed = await refresh();
    if (renewed) return renewed.access_token;
  }
  return signIn();
}

/** After a 401: one refresh; if it fails, the sign-in page (never resolves). */
export async function renewAfterRejection(): Promise<string> {
  const renewed = await refresh();
  return renewed ? renewed.access_token : signIn();
}

/** The signed-in user's email, signing in first if needed. Null when sign-in is off. */
export async function ensureSession(): Promise<string | null> {
  if (!authEnabled) return null;
  await getAccessToken();
  const user = await userManager().getUser();
  return typeof user?.profile.email === 'string' ? user.profile.email : '';
}

/** Finish the sign-in on the callback page; returns where to go next. */
export async function completeSignIn(): Promise<string> {
  const user = await userManager().signinRedirectCallback();
  return safeReturnTo((user.state as Partial<SignInState> | undefined)?.returnTo);
}

/** Revoke the refresh token, forget the session and end Cognito's own session too. */
export async function signOut(): Promise<void> {
  if (!authEnabled) return;
  const users = userManager();
  // Revoking needs the stored user, so it goes first; signing out continues even if it fails.
  await users.revokeTokens().catch(() => undefined);
  await users.removeUser();
  const params = new URLSearchParams({
    client_id: PUBLIC_COGNITO_CLIENT_ID!,
    logout_uri: `${window.location.origin}/`,
  });
  window.location.assign(cognitoUrl(`/logout?${params}`));
}
