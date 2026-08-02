"""Helpers for real Azure AD SSO using MSAL (confidential client, auth-code flow).

The MSAL token cache is a `msal.SerializableTokenCache` persisted per-user inside
the Django session, so no server-side token storage is required.
"""

import msal
from django.conf import settings


def _load_cache(request):
    cache = msal.SerializableTokenCache()
    if request.session.get("token_cache"):
        cache.deserialize(request.session["token_cache"])
    return cache


def _save_cache(request, cache):
    if cache.has_state_changed:
        request.session["token_cache"] = cache.serialize()


def _build_msal_app(cache=None):
    return msal.ConfidentialClientApplication(
        settings.AZURE_AD_CLIENT_ID,
        authority=settings.AZURE_AD_AUTHORITY,
        client_credential=settings.AZURE_AD_CLIENT_SECRET,
        token_cache=cache,
    )


def get_auth_url(request, scopes=None):
    """Return the Microsoft login URL to redirect the user to, and stash `state`."""
    msal_app = _build_msal_app()
    flow = msal_app.initiate_auth_code_flow(
        scopes or settings.AZURE_AD_SCOPES,
        redirect_uri=settings.AZURE_AD_REDIRECT_URI,
    )
    # `flow` contains the state/nonce/PKCE verifier needed to complete the flow;
    # keep it in the session so the callback view can validate the response.
    request.session["auth_flow"] = flow
    return flow["auth_uri"]


def acquire_token_by_auth_code_response(request, auth_response):
    """Complete the auth-code flow using the query params returned to the callback."""
    cache = _load_cache(request)
    msal_app = _build_msal_app(cache)
    flow = request.session.pop("auth_flow", {})
    result = msal_app.acquire_token_by_auth_code_flow(flow, auth_response)
    _save_cache(request, cache)
    return result


def get_token_silent(request, scopes=None):
    """Return a valid access token from the cache, refreshing silently if needed."""
    cache = _load_cache(request)
    msal_app = _build_msal_app(cache)
    accounts = msal_app.get_accounts()
    if not accounts:
        return None
    result = msal_app.acquire_token_silent(scopes or settings.AZURE_AD_SCOPES, account=accounts[0])
    _save_cache(request, cache)
    if result and "access_token" in result:
        return result["access_token"]
    return None
