/**
 * SmartBiz AI - Modular Firebase Authentication Client Helpers
 * Fetches public Firebase Web App config from /api/auth/firebase-config
 * and loads Firebase Modular SDK v11 (App + Auth) from Google gstatic CDN.
 */

const FIREBASE_APP_CDN = 'https://www.gstatic.com/firebasejs/11.6.0/firebase-app.js';
const FIREBASE_AUTH_CDN = 'https://www.gstatic.com/firebasejs/11.6.0/firebase-auth.js';

let cachedContext = null;
let initPromise = null;
let googlePopupInFlight = false;

export function mapFirebaseError(error, fallbackMessage = 'Authentication failed. Please try again.') {
    const code = error && error.code ? String(error.code) : '';

    switch (code) {
        case 'auth/invalid-credential':
        case 'auth/wrong-password':
        case 'auth/user-not-found':
        case 'auth/invalid-email':
            return 'Invalid email or password.';
        case 'auth/user-disabled':
            return 'This account has been disabled.';
        case 'auth/too-many-requests':
            return 'Too many attempts. Please wait a moment and try again.';
        case 'auth/network-request-failed':
            return 'Network error while contacting authentication service. Please check your connection.';
        case 'auth/popup-closed-by-user':
            return 'Google sign-in window was closed before completing sign-in.';
        case 'auth/cancelled-popup-request':
            return 'A Google sign-in window is already open.';
        case 'auth/popup-blocked':
            return 'Browser blocked the sign-in popup. Please allow popups for this site and try again.';
        case 'auth/account-exists-with-different-credential':
            return 'An account already exists with this email using a different sign-in method.';
        case 'auth/provider-already-linked':
            return 'Email and password sign-in is already linked to this account.';
        case 'auth/weak-password':
            return 'Password must be at least 10 characters long.';
        case 'auth/requires-recent-login':
            return 'For security, please verify with Google again before setting your password.';
        default:
            if (error && error.message && !code.startsWith('auth/')) {
                return error.message;
            }
            return fallbackMessage;
    }
}

export async function fetchPublicFirebaseConfig() {
    const response = await fetch('/api/auth/firebase-config', {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store'
    });

    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.configured || !data.config) {
        throw new Error('Authentication service is not configured on the server yet.');
    }
    return data.config;
}

export async function isEnrollmentAvailable() {
    try {
        const response = await fetch('/api/admin/setup-status', {
            method: 'GET',
            credentials: 'same-origin',
            cache: 'no-store'
        });
        if (!response.ok) {
            return { available: false, ok: false, status: response.status };
        }
        const data = await response.json().catch(() => null);
        const available = Boolean(
            data && data.setup_required === true && data.enrolled === false
        );
        return { available, ok: true, status: response.status };
    } catch (_error) {
        return { available: false, ok: false, status: 0 };
    }
}

export async function loadFirebaseAuth() {
    if (cachedContext) {
        return cachedContext;
    }
    if (initPromise) {
        return initPromise;
    }

    initPromise = (async () => {
        const config = await fetchPublicFirebaseConfig();
        const [{ initializeApp, getApps }, authModule] = await Promise.all([
            import(FIREBASE_APP_CDN),
            import(FIREBASE_AUTH_CDN)
        ]);

        const existingApps = getApps();
        const app = existingApps.length > 0 ? existingApps[0] : initializeApp(config);
        const auth = authModule.getAuth(app);

        cachedContext = { app, auth, authModule };
        return cachedContext;
    })();

    try {
        return await initPromise;
    } catch (error) {
        initPromise = null;
        throw error;
    }
}

export function isGooglePopupInFlight() {
    return googlePopupInFlight;
}

export async function signInWithEmail(email, password) {
    const { auth, authModule } = await loadFirebaseAuth();
    const credential = await authModule.signInWithEmailAndPassword(auth, email, password);
    const idToken = await credential.user.getIdToken(true);
    return { user: credential.user, idToken };
}

export async function signInWithGoogle() {
    if (googlePopupInFlight) {
        const duplicateError = new Error('A Google sign-in window is already open.');
        duplicateError.code = 'auth/cancelled-popup-request';
        throw duplicateError;
    }

    googlePopupInFlight = true;
    try {
        const { auth, authModule } = await loadFirebaseAuth();
        const provider = new authModule.GoogleAuthProvider();
        provider.setCustomParameters({ prompt: 'select_account' });
        const credential = await authModule.signInWithPopup(auth, provider);
        const idToken = await credential.user.getIdToken(true);
        return { user: credential.user, idToken };
    } finally {
        googlePopupInFlight = false;
    }
}

export async function linkEmailPassword(email, password) {
    const { auth, authModule } = await loadFirebaseAuth();
    const user = auth.currentUser;
    if (!user) {
        throw new Error('Please verify with Google first.');
    }

    const emailCred = authModule.EmailAuthProvider.credential(email, password);
    try {
        await authModule.linkWithCredential(user, emailCred);
    } catch (error) {
        if (error && error.code === 'auth/provider-already-linked') {
            await authModule.updatePassword(user, password);
        } else {
            throw error;
        }
    }

    const idToken = await user.getIdToken(true);
    return { user, idToken };
}

export async function sendResetEmail(email) {
    const { auth, authModule } = await loadFirebaseAuth();
    await authModule.sendPasswordResetEmail(auth, email);
}

export async function firebaseSignOut() {
    try {
        const { auth, authModule } = await loadFirebaseAuth();
        if (auth.currentUser) {
            await authModule.signOut(auth);
        }
    } catch (_error) {
        // Ignore sign-out errors if Firebase config is not loaded or network is unavailable.
    }
}
