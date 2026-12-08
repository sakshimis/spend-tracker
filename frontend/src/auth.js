// Sign-in. Production uses Amazon Cognito; local development (VITE_DEV_AUTH=true) skips it.
import { AuthenticationDetails, CognitoUser, CognitoUserPool } from "amazon-cognito-identity-js";

export const DEV_AUTH = import.meta.env.VITE_DEV_AUTH === "true";

const pool = DEV_AUTH
  ? null
  : new CognitoUserPool({
      UserPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID,
      ClientId: import.meta.env.VITE_COGNITO_CLIENT_ID,
    });

function roleFromToken(idToken) {
  const groups = idToken.payload["cognito:groups"] || [];
  if (groups.includes("admin")) return "admin";
  if (groups.includes("analyst")) return "analyst";
  return "customer";
}

function toUser(session) {
  const id = session.getIdToken();
  return { email: id.payload.email, role: roleFromToken(id), token: id.getJwtToken() };
}

// Resolves to {user} when signed in, or {needsNewPassword, complete(newPassword)} on first sign-in.
export function signIn(email, password) {
  if (DEV_AUTH) throw new Error("Use devSignIn in local development");
  const cognitoUser = new CognitoUser({ Username: email, Pool: pool });
  const details = new AuthenticationDetails({ Username: email, Password: password });
  return new Promise((resolve, reject) => {
    cognitoUser.authenticateUser(details, {
      onSuccess: (session) => resolve({ user: toUser(session) }),
      onFailure: (err) => reject(new Error(err.message || "Sign-in failed")),
      newPasswordRequired: () =>
        resolve({
          needsNewPassword: true,
          complete: (newPassword) =>
            new Promise((ok, fail) =>
              cognitoUser.completeNewPasswordChallenge(newPassword, {}, {
                onSuccess: (session) => ok({ user: toUser(session) }),
                onFailure: (err) => fail(new Error(err.message || "Could not set the password")),
              }),
            ),
        }),
    });
  });
}

// Restores a saved Cognito session (refreshing the token if needed).
export function currentUser() {
  if (DEV_AUTH) {
    const saved = sessionStorage.getItem("devUser");
    return Promise.resolve(saved ? JSON.parse(saved) : null);
  }
  const cognitoUser = pool.getCurrentUser();
  if (!cognitoUser) return Promise.resolve(null);
  return new Promise((resolve) =>
    cognitoUser.getSession((err, session) => resolve(err || !session?.isValid() ? null : toUser(session))),
  );
}

export function devSignIn(sub, role) {
  const user = { email: `${sub}@example.com`, role, sub, token: null };
  sessionStorage.setItem("devUser", JSON.stringify(user));
  return user;
}

export function signOut() {
  if (DEV_AUTH) sessionStorage.removeItem("devUser");
  else pool.getCurrentUser()?.signOut();
}
