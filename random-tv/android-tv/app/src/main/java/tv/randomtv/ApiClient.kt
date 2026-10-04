package tv.randomtv

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

class ApiException(val status: Int, message: String) : Exception(message)

data class ChannelNow(
    val episodeId: Int,
    val series: String,
    val season: Int,
    val episode: Int,
    val title: String?,
    val videoUrl: String,
    val startedAt: String,
    val offsetSeconds: Long,
) {
    /** Identifies one airing of an episode (the same episode can air again later). */
    val key: String get() = "$episodeId-$startedAt"

    val label: String
        get() = "$series · T$season E$episode" + (if (title.isNullOrEmpty()) "" else " · $title")
}

/** Blocking calls to the random-tv API. Never call from the main thread. */
object ApiClient {
    private const val CONNECT_TIMEOUT_MS = 5_000
    private const val READ_TIMEOUT_MS = 10_000

    fun login(baseUrl: String, username: String, password: String): String {
        val body = "username=${encode(username)}&password=${encode(password)}"
        val conn = open("$baseUrl/api/auth/login")
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
        conn.outputStream.use { it.write(body.toByteArray()) }
        return JSONObject(read(conn)).getString("access_token")
    }

    fun channelNow(baseUrl: String, token: String): ChannelNow {
        val conn = open("$baseUrl/api/channel/now")
        conn.setRequestProperty("Authorization", "Bearer $token")
        val json = JSONObject(read(conn))
        return ChannelNow(
            episodeId = json.getInt("episode_id"),
            series = json.getString("series"),
            season = json.getInt("season"),
            episode = json.getInt("episode"),
            title = if (json.isNull("title")) null else json.getString("title"),
            videoUrl = json.getString("video_url"),
            startedAt = json.getString("started_at"),
            offsetSeconds = json.getLong("offset_seconds"),
        )
    }

    private fun open(url: String): HttpURLConnection {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = CONNECT_TIMEOUT_MS
        conn.readTimeout = READ_TIMEOUT_MS
        return conn
    }

    private fun read(conn: HttpURLConnection): String {
        try {
            val status = conn.responseCode
            if (status in 200..299) {
                return conn.inputStream.bufferedReader().use { it.readText() }
            }
            val error = conn.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
            val detail = try {
                JSONObject(error).getString("detail")
            } catch (e: Exception) {
                "HTTP $status"
            }
            throw ApiException(status, detail)
        } finally {
            conn.disconnect()
        }
    }

    private fun encode(value: String): String = URLEncoder.encode(value, "UTF-8")
}
