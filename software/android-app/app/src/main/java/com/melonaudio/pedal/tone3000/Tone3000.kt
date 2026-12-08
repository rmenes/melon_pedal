package com.melonaudio.pedal.tone3000

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom

/*
 * TONE3000 (https://www.tone3000.com/api): sign-in with OAuth + PKCE in the phone's browser, the bounded
 * tone lists, the Select flow (TONE3000's own catalog page, then back here with a tone id) and a tone's models.
 * The app never downloads the model files itself: it asks the pedal to fetch them (op "t3k_download") with
 * the model's URL and the access token, over the pedal's own internet connection (melon_pedald/tone3000.py).
 *
 * The publishable client id comes from the build (BuildConfig.TONE3000_CLIENT_ID, from TONE3000_CLIENT_ID in
 * local.properties or the environment; never in the repository). The redirect URI melonpedal://tone3000 must be
 * registered for that client on TONE3000.
 */

data class T3kUser(val username: String, val avatar: String?)

data class T3kTone(
    val id: Long,
    val title: String,
    val gear: String,
    val format: String,          // nam / ir / aida-x / ...
    val user: T3kUser?,
    val image: String?,
    val modelsCount: Int,
    val url: String?,
) {
    /** The pedal can use NAM / AIDA-X models (Melon NAM) and IRs (Melon Cab). */
    val usable: Boolean get() = format in setOf("nam", "ir", "aida-x")
}

data class T3kModel(val id: Long, val name: String, val size: String?, val url: String, val toneId: Long)

class Tone3000Exception(msg: String, val code: Int = 0) : IOException(msg)

class Tone3000(context: Context, private val clientId: String) {
    companion object {
        const val API = "https://www.tone3000.com/api/v1"
        const val REDIRECT = "melonpedal://tone3000"
        private val random = SecureRandom()

        private fun b64(bytes: ByteArray): String =
            Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)

        fun verifier(): String = ByteArray(48).also { random.nextBytes(it) }.let(::b64)
        fun challenge(verifier: String): String =
            b64(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII)))

        private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")
    }

    private val prefs = context.applicationContext.getSharedPreferences("tone3000", Context.MODE_PRIVATE)

    val configured: Boolean get() = clientId.isNotBlank()
    val signedIn: Boolean get() = prefs.getString("refresh", null) != null || prefs.getString("access", null) != null

    // ------------------------------------------------------------------------------ sign-in
    /**
     * The browser intent for the authorization page. [prompt]: null = sign in only, "select_tone" = sign in
     * if needed, then TONE3000's tone browser; the redirect then carries a tone_id.
     */
    fun authorizeIntent(prompt: String? = null): Intent {
        val v = verifier()
        val state = verifier().take(24)
        prefs.edit().putString("verifier", v).putString("state", state).apply()
        val q = StringBuilder("$API/oauth/authorize?client_id=${enc(clientId)}")
            .append("&redirect_uri=${enc(REDIRECT)}&response_type=code")
            .append("&code_challenge=${challenge(v)}&code_challenge_method=S256&state=$state")
        if (prompt != null) q.append("&prompt=$prompt")
        return Intent(Intent.ACTION_VIEW, Uri.parse(q.toString())).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    /** Result of the browser coming back to melonpedal://tone3000: the tone the user picked (Select), or null. */
    data class Callback(val toneId: Long?, val canceled: Boolean)

    suspend fun handleRedirect(uri: Uri): Callback = withContext(Dispatchers.IO) {
        uri.getQueryParameter("error")?.let { throw Tone3000Exception("TONE3000: $it") }
        val canceled = uri.getQueryParameter("canceled") == "true"
        val toneId = uri.getQueryParameter("tone_id")?.toLongOrNull()
        val code = uri.getQueryParameter("code")
        if (code != null) {
            val want = prefs.getString("state", null)
            if (want == null || uri.getQueryParameter("state") != want) throw Tone3000Exception("sign-in answer did not match: try again")
            val body = "grant_type=authorization_code&code=${enc(code)}&code_verifier=${enc(prefs.getString("verifier", "") ?: "")}" +
                "&redirect_uri=${enc(REDIRECT)}&client_id=${enc(clientId)}"
            saveTokens(post("$API/oauth/token", body))
            prefs.edit().remove("verifier").remove("state").apply()
        }
        Callback(toneId, canceled)
    }

    fun signOut() = prefs.edit().clear().apply()

    private fun saveTokens(o: JSONObject) {
        val access = o.optString("access_token").ifEmpty { throw Tone3000Exception("TONE3000 gave no access token") }
        val expires = System.currentTimeMillis() + o.optLong("expires_in", 3600) * 1000L
        prefs.edit()
            .putString("access", access)
            .putLong("expires", expires)
            .apply { o.optString("refresh_token").takeIf { it.isNotEmpty() }?.let { putString("refresh", it) } }
            .apply()
    }

    /** A valid access token (refreshed when it is about to run out). Throws when the user must sign in again. */
    suspend fun token(): String = withContext(Dispatchers.IO) {
        val access = prefs.getString("access", null)
        if (access != null && System.currentTimeMillis() < prefs.getLong("expires", 0L) - 60_000L) return@withContext access
        val refresh = prefs.getString("refresh", null) ?: throw Tone3000Exception("sign in to TONE3000", 401)
        try {
            saveTokens(post("$API/oauth/token",
                "grant_type=refresh_token&refresh_token=${enc(refresh)}&client_id=${enc(clientId)}"))
        } catch (e: Tone3000Exception) {
            if (e.code == 400 || e.code == 401) signOut()               // invalid_grant: the refresh token expired
            throw Tone3000Exception("sign in to TONE3000 again", 401)
        }
        prefs.getString("access", null)!!
    }

    // ------------------------------------------------------------------------------- reading
    suspend fun favorites(): List<T3kTone> = tones(get("/tones/favorited?page=1&page_size=50"))
    suspend fun downloaded(): List<T3kTone> = tones(get("/tones/downloaded?page=1&page_size=50"))
    suspend fun trending(): List<T3kTone> = tones(get("/tones/trending"))
    suspend fun tone(id: Long): T3kTone = parseTone(get("/tones/$id"))

    suspend fun models(toneId: Long): List<T3kModel> {
        val o = get("/models?tone_id=$toneId&page=1&page_size=100")
        val arr = o.optJSONArray("data") ?: JSONArray()
        return (0 until arr.length()).map {
            val m = arr.getJSONObject(it)
            T3kModel(m.optLong("id"), m.optString("name"), m.optString("size").ifEmpty { null },
                     m.optString("model_url"), m.optLong("tone_id", toneId))
        }.filter { it.url.startsWith("https://") }
    }

    private fun tones(o: JSONObject): List<T3kTone> {
        val arr = o.optJSONArray("data") ?: JSONArray()
        return (0 until arr.length()).map { parseTone(arr.getJSONObject(it)) }
    }

    private fun parseTone(t: JSONObject): T3kTone {
        val u = t.optJSONObject("user")
        val images = t.optJSONArray("images")
        return T3kTone(
            id = t.optLong("id"),
            title = t.optString("title"),
            gear = t.optString("gear"),
            format = t.optString("format", t.optString("platform")),
            user = u?.let { T3kUser(it.optString("username"), it.optString("avatar_url").ifEmpty { null }) },
            image = if (images != null && images.length() > 0) images.optString(0) else null,
            modelsCount = t.optInt("models_count"),
            url = t.optString("url").ifEmpty { null },
        )
    }

    // ---------------------------------------------------------------------------------- HTTP
    private suspend fun get(path: String): JSONObject = withContext(Dispatchers.IO) {
        val tok = token()
        val c = URL(API + path).openConnection() as HttpURLConnection
        c.setRequestProperty("Authorization", "Bearer $tok")
        c.setRequestProperty("Accept", "application/json")
        read(c)
    }

    private fun post(url: String, body: String): JSONObject {
        val c = URL(url).openConnection() as HttpURLConnection
        c.requestMethod = "POST"
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
        c.setRequestProperty("Accept", "application/json")
        c.outputStream.use { it.write(body.toByteArray()) }
        return read(c)
    }

    private fun read(c: HttpURLConnection): JSONObject {
        c.connectTimeout = 15_000
        c.readTimeout = 20_000
        try {
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
            if (code !in 200..299) {
                val why = try { JSONObject(text).let { it.optString("error_description").ifEmpty { it.optString("error") } } } catch (e: Exception) { "" }
                throw Tone3000Exception(when (code) {
                    401 -> "sign in to TONE3000 again"
                    403 -> "TONE3000 refused this" + if (why.isNotEmpty()) " ($why)" else ""
                    404 -> "not found on TONE3000"
                    429 -> "TONE3000 is busy (too many requests): try again in a minute"
                    else -> "TONE3000 answered $code" + if (why.isNotEmpty()) ": $why" else ""
                }, code)
            }
            return if (text.trimStart().startsWith("[")) JSONObject().put("data", JSONArray(text)) else JSONObject(text)
        } finally {
            c.disconnect()
        }
    }
}
