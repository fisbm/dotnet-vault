using System;
using System.Net;
using System.Net.Http;
using System.Net.Security;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;

using var key = RSA.Create(2048);
var request = new CertificateRequest("CN=localhost", key, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
var names = new SubjectAlternativeNameBuilder();
names.AddDnsName("localhost");
names.AddIpAddress(IPAddress.Loopback);
request.CertificateExtensions.Add(names.Build());
using var certificate = request.CreateSelfSigned(DateTimeOffset.UtcNow.AddMinutes(-1), DateTimeOffset.UtcNow.AddHours(1));
var builder = WebApplication.CreateBuilder(args);
builder.WebHost.ConfigureKestrel(server =>
{
    server.Listen(IPAddress.Loopback, 5080);
    server.Listen(IPAddress.Loopback, 5443, listener => listener.UseHttps(options =>
    {
        options.ServerCertificate = certificate;
        options.SslProtocols = SslProtocols.Tls12 | SslProtocols.Tls13;
    }));
});
await using var app = builder.Build();
app.MapGet("/probe", () => "vault-http-tls-ok");
await app.StartAsync();
try
{
    using var plain = new HttpClient(new HttpClientHandler { UseProxy = false });
    plain.Timeout = TimeSpan.FromSeconds(15);
    if (await plain.GetStringAsync("http://127.0.0.1:5080/probe") != "vault-http-tls-ok")
        throw new Exception("HTTP response mismatch");
    foreach (var protocol in new[] { SslProtocols.Tls12, SslProtocols.Tls13 })
    {
        using var handler = new HttpClientHandler { UseProxy = false, SslProtocols = protocol };
        // Trust only this ephemeral certificate, while retaining hostname checks.
        handler.ServerCertificateCustomValidationCallback = (_, peer, _, errors) =>
            peer != null && peer.GetCertHashString() == certificate.GetCertHashString()
            && (errors & SslPolicyErrors.RemoteCertificateNameMismatch) == 0;
        using var client = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(15) };
        if (await client.GetStringAsync("https://127.0.0.1:5443/probe") != "vault-http-tls-ok")
            throw new Exception("TLS response mismatch");
        Console.WriteLine("Verified local HTTPS using " + protocol);
    }
    Console.WriteLine("vault-http-tls-ok");
}
finally
{
    await app.StopAsync();
}
