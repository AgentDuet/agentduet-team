using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Threading.Tasks;

namespace AgentDuetTeam;

internal sealed class DaemonApi(Uri site)
{
    private readonly HttpClient client = new() { Timeout = TimeSpan.FromSeconds(30) };
    private readonly Uri site = site;

    private Uri Url(string path)
    {
        var builder = new UriBuilder(new Uri(site, path));
        var original = builder.Query.TrimStart('?');
        builder.Query = original + (original.Length > 0 ? "&" : "") + site.Query.TrimStart('?');
        return builder.Uri;
    }

    public async Task<JsonElement> Get(string path)
    {
        try
        {
            using var reply = await client.GetAsync(Url(path));
            if (!reply.IsSuccessStatusCode) return Error(reply.StatusCode == System.Net.HttpStatusCode.Unauthorized
                ? "This window is signed out. Reopen AgentDuet Team." : "The recording service did not answer.");
            using var doc = JsonDocument.Parse(await reply.Content.ReadAsStringAsync());
            return doc.RootElement.Clone();
        }
        catch (Exception) { return Error("The recording service did not answer."); }
    }

    public async Task<JsonElement> Post(string path, object body)
    {
        try
        {
            using var reply = await client.PostAsJsonAsync(Url(path), body);
            if (!reply.IsSuccessStatusCode) return Error(reply.StatusCode == System.Net.HttpStatusCode.Unauthorized
                ? "This window is signed out. Reopen AgentDuet Team." : "The recording service did not answer.");
            using var doc = JsonDocument.Parse(await reply.Content.ReadAsStringAsync());
            return doc.RootElement.Clone();
        }
        catch (Exception) { return Error("The recording service did not answer."); }
    }

    public async Task<byte[]> Download(string path) => await client.GetByteArrayAsync(Url(path));

    private static JsonElement Error(string message) =>
        JsonSerializer.SerializeToElement(new { ok = false, message });
}

internal static class JsonValue
{
    public static JsonElement At(this JsonElement row, string key) =>
        row.ValueKind == JsonValueKind.Object && row.TryGetProperty(key, out var value) ? value : default;
    public static string Str(this JsonElement row, string key) =>
        row.At(key).ValueKind == JsonValueKind.String ? row.At(key).GetString() ?? "" : "";
    public static bool Bool(this JsonElement row, string key) =>
        row.At(key).ValueKind is JsonValueKind.True;
    public static int Number(this JsonElement row, string key) =>
        row.At(key).ValueKind == JsonValueKind.Number ? row.At(key).GetInt32() : 0;
    public static IEnumerable<JsonElement> Array(this JsonElement row, string key) =>
        row.At(key).ValueKind == JsonValueKind.Array ? row.At(key).EnumerateArray().ToArray() : [];
}
