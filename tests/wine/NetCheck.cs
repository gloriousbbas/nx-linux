// Checks the parts of .NET Framework 4.8 that NX needs on Wine.
// Build inside the prefix with Framework64\v4.0.30319\csc.exe
using System;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

static class NetCheck
{
    static int failed;

    static void Check(string name, Func<object> test)
    {
        object result;
        bool ok;
        try { result = test(); ok = !(result is bool) || (bool)result; }
        catch (Exception e) { result = e.GetType().Name + ": " + e.Message; ok = false; }
        if (!ok) failed++;
        Console.WriteLine((ok ? "ok    " : "FAIL  ") + name + (result is bool ? "" : "  " + result));
    }

    [STAThread]
    static int Main()
    {
        byte[] data = Encoding.ASCII.GetBytes("nx");
        Check("CLR", () => Environment.Version + " on " + Environment.OSVersion.Version);
        Check("DSA sign and verify", () => { using (var d = new DSACryptoServiceProvider(1024)) return d.VerifyData(data, d.SignData(data)); });
        Check("DSA private key as XML", () =>
        {
            using (var a = new DSACryptoServiceProvider(1024))
            using (var b = new DSACryptoServiceProvider())
            {
                b.FromXmlString(a.ToXmlString(true));
                return a.VerifyData(data, b.SignData(data));
            }
        });
        Check("DSA public key as XML", () =>
        {
            using (var a = new DSACryptoServiceProvider(1024))
            using (var b = new DSACryptoServiceProvider())
            {
                b.FromXmlString(a.ToXmlString(false));
                return b.VerifyData(data, a.SignData(data));
            }
        });
        Check("RSA", () => { using (var r = new RSACryptoServiceProvider(2048)) return r.VerifyData(data, "SHA256", r.SignData(data, "SHA256")); });
        Check("HttpListener stops while waiting", () =>
        {
            var l = new HttpListener();
            l.Prefixes.Add("http://localhost:48123/");
            l.Start();
            var t = new Thread(() => { try { l.GetContext(); } catch (HttpListenerException) { } catch (ObjectDisposedException) { } });
            t.Start();
            Thread.Sleep(300);
            l.Stop();
            return t.Join(5000);
        });
        Check("WPF draws text", () =>
        {
            var text = new TextBlock { Text = "Siemens NX", FontSize = 40, Foreground = Brushes.Black, Background = Brushes.White };
            text.Measure(new Size(400, 100));
            text.Arrange(new Rect(0, 0, 400, 100));
            var bmp = new RenderTargetBitmap(400, 100, 96, 96, PixelFormats.Pbgra32);
            bmp.Render(text);
            var px = new byte[400 * 100 * 4];
            bmp.CopyPixels(px, 1600, 0);
            int dark = 0;
            for (int i = 0; i < px.Length; i += 4) if (px[i + 3] == 255 && px[i] < 100) dark++;
            return dark > 200 ? (object)(dark + " dark pixels") : false;
        });
        Check("WPF window opens", () =>
        {
            var w = new Window { Title = "nx-linux check", Width = 300, Height = 120, Content = new Button { Content = "OK" } };
            bool drawn = false;
            w.ContentRendered += (s, e) => { drawn = true; w.Close(); };
            var timeout = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromSeconds(15) };
            timeout.Tick += (s, e) => w.Close();
            timeout.Start();
            w.ShowDialog();
            return drawn;
        });
        Console.WriteLine(failed + " failed");
        return failed;
    }
}
