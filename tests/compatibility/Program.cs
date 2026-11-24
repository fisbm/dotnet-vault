using System;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Threading.Tasks;

class Program
{
    static void Main()
    {
        if (1234.5m.ToString("N1", new CultureInfo("de-DE")) != "1.234,5")
            throw new Exception("ICU globalization failed");
        using (var sha = SHA256.Create())
            if (Convert.ToBase64String(sha.ComputeHash(new byte[0])) != "47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=" )
                throw new Exception("SHA256 failed");
        using (var rsa = RSA.Create())
        {
            var data = new byte[] {1, 2, 3};
            var signature = rsa.SignData(data, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
            if (!rsa.VerifyData(data, signature, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1))
                throw new Exception("Native RSA failed");
        }
        using (var memory = new MemoryStream())
        {
            using (var gzip = new GZipStream(memory, CompressionMode.Compress, true))
                gzip.WriteByte(42);
            memory.Position = 0;
            using (var gzip = new GZipStream(memory, CompressionMode.Decompress))
                if (gzip.ReadByte() != 42) throw new Exception("Compression failed");
        }
        if (Task.Run(() => 42).Result != 42) throw new Exception("Threading failed");
        Console.WriteLine("vault-probe-ok");
    }
}
