package tv.randomtv

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

class ApiException(val status: Int, message: String) : Exception(message)

private const val DOCUMENTARY = "documentary"

/** "T1 E3 · Título" for a series; just the title for documentaries, which have no seasons. */
private fun episodeLabel(contentType: String, season: Int, episode: Int, title: String?): String =
    when {
        contentType == DOCUMENTARY && !title.isNullOrEmpty() -> title
        contentType == DOCUMENTARY -> "Vídeo $episode"
        title.isNullOrEmpty() -> "T$season E$episode"
        else -> "T$season E$episode · $title"
    }

/** A channel the user can choose to watch. */
data class Channel(
    val id: Int,
    val name: String,
    val contentType: String,
    val episodeCount: Int,
    val currentTitle: String?,
    val currentSeason: Int,
    val currentEpisode: Int,
) {
    val isDocumentary: Boolean get() = contentType == DOCUMENTARY

    val currentLabel: String
        get() = episodeLabel(contentType, currentSeason, currentEpisode, currentTitle)
}

data class ChannelNow(
    val channelId: Int,
    val channelName: String,
    val contentType: String,
    val episodeId: Int,
    val season: Int,
    val episode: Int,
    val title: String?,
    val videoUrl: String,
    val startedAt: String,
    val offsetSeconds: Long,
) {
    /** Identifies one airing of an episode (the same episode can air again later). */
    val key: String get() = "$channelId-$episodeId-$startedAt"

    val label: String get() = "$channelName · " + episodeLabel(contentType, season, episode, title)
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

    /** Channels that can be watched right now. */
    fun channels(baseUrl: String, token: String): List<Channel> {
        val list = JSONArray(get("$baseUrl/api/channels", token))
        return (0 until list.length()).map { index ->
            val json = list.getJSONObject(index)
            Channel(
                id = json.getInt("id"),
                name = json.getString("name"),
                contentType = json.getString("content_type"),
                episodeCount = json.getInt("episode_count"),
                currentTitle = json.optionalString("current_title"),
                currentSeason = json.getInt("current_season"),
                currentEpisode = json.getInt("current_episode"),
            )
        }
    }

    /** What is on air on one channel, and how far into it the channel is. */
    fun channelNow(baseUrl: String, token: String, channelId: Int): ChannelNow {
        val json = JSONObject(get("$baseUrl/api/channels/$channelId/now", token))
        return ChannelNow(
            channelId = json.getInt("channel_id"),
            channelName = json.getString("channel_name"),
            contentType = json.getString("content_type"),
            episodeId = json.getInt("episode_id"),
            season = json.getInt("season"),
            episode = json.getInt("episode"),
            title = json.optionalString("title"),
            videoUrl = json.getString("video_url"),
            startedAt = json.getString("started_at"),
            offsetSeconds = json.getLong("offset_seconds"),
        )
    }

    private fun JSONObject.optionalString(name: String): String? =
        if (isNull(name)) null else getString(name)

    private fun get(url: String, token: String): String {
        val conn = open(url)
        conn.setRequestProperty("Authorization", "Bearer $token")
        return read(conn)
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
