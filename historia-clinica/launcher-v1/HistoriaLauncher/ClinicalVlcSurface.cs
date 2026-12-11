using System;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class ClinicalVlcSurface : IDisposable
{
    readonly Form form;
    readonly WebView2 web;
    readonly Uri origin;
    readonly Panel surface=new(){BackColor=Color.Black,Visible=false};
    readonly Panel video=new(){Dock=DockStyle.Fill,BackColor=Color.Black};
    static readonly Color HudBackground=Color.FromArgb(239,246,252);
    static readonly Color HudText=Color.FromArgb(20,56,83);
    static readonly Color HudAccent=Color.FromArgb(19,89,145);
    readonly FlowLayoutPanel controls=new(){Dock=DockStyle.Bottom,Height=48,BackColor=HudBackground,WrapContents=false,Padding=new Padding(8,4,8,4),AutoScroll=true};
    readonly TrackBar seek=new(){Dock=DockStyle.Bottom,Height=26,Minimum=0,Maximum=1000,TickStyle=TickStyle.None,BackColor=HudBackground};
    readonly Label time=new(){AutoSize=true,ForeColor=HudText,Font=new Font("Segoe UI",11,FontStyle.Bold),Margin=new Padding(8,8,10,0)};
    readonly Button play=new(){Text="Pausa",AutoSize=true};
    readonly System.Windows.Forms.Timer timer=new(){Interval=250};
    readonly HttpClient http=new(new HttpClientHandler{AllowAutoRedirect=false,UseProxy=false}){Timeout=TimeSpan.FromSeconds(15)};
    IntPtr dll,core,instance,player;
    string session="", streamToken="";
    bool announcedPlaying;
    long lease;
    bool seeking,expanded,disposed;
    Rectangle normal;
    int epoch;
    static void StyleHudButton(Button button,bool primary=false)
    {
        button.Font=new Font("Segoe UI",10,FontStyle.Bold);
        button.AutoSize=true;button.MinimumSize=new Size(80,32);button.Padding=new Padding(8,0,8,0);
        button.Margin=new Padding(3,1,3,1);button.FlatStyle=FlatStyle.Flat;
        button.FlatAppearance.BorderSize=1;button.FlatAppearance.BorderColor=Color.FromArgb(155,186,208);
        button.UseVisualStyleBackColor=false;
        button.BackColor=primary?HudAccent:Color.White;button.ForeColor=primary?Color.White:HudText;
        button.Cursor=Cursors.Hand;
    }
    public ClinicalVlcSurface(Form form,WebView2 web,string target)
    {
        this.form=form;this.web=web;origin=new Uri(target);
        surface.Controls.Add(video);surface.Controls.Add(seek);surface.Controls.Add(controls);
        StyleHudButton(play,true);controls.Controls.Add(play);controls.Controls.Add(time);
        var volumeLabel=new Label{Text="Vol.",AutoSize=true,ForeColor=HudText,Font=new Font("Segoe UI",10,FontStyle.Bold),Margin=new Padding(3,8,0,0)};
        var volume=new TrackBar{Minimum=0,Maximum=100,Value=80,Width=74,Height=34,TickStyle=TickStyle.None,BackColor=HudBackground,AccessibleName="Volumen",Margin=new Padding(0,0,5,0)};
        var rate=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,Width=70,Font=new Font("Segoe UI",10),BackColor=Color.White,ForeColor=HudText,AccessibleName="Velocidad de reproducción",Margin=new Padding(3,5,8,0)};
        rate.Items.AddRange(new object[]{"0.5","0.75","1.0","1.25","1.5","2.0"});rate.SelectedIndex=2;
        var full=new Button{Text="Ampliar",AutoSize=true};
        var close=new Button{Text="Cerrar visor",AutoSize=true};
        StyleHudButton(full);StyleHudButton(close);
        controls.Controls.Add(volumeLabel);controls.Controls.Add(volume);controls.Controls.Add(rate);controls.Controls.Add(full);controls.Controls.Add(close);
        play.Click+=(_,_)=>Safe(()=>{if(player==IntPtr.Zero)return;int s=Fn<GetInt>("libvlc_media_player_get_state")(player);if(s==3||s==4)Fn<SetInt>("libvlc_media_player_set_pause")(player,s==3?1:0);else{if(s==6)Fn<VoidPtr>("libvlc_media_player_stop")(player);Fn<GetInt>("libvlc_media_player_play")(player);}});
        volume.ValueChanged+=(_,_)=>Safe(()=>{if(player!=IntPtr.Zero)Fn<SetIntResult>("libvlc_audio_set_volume")(player,volume.Value);});
        rate.SelectedIndexChanged+=(_,_)=>Safe(()=>{if(player!=IntPtr.Zero&&float.TryParse(rate.Text,System.Globalization.NumberStyles.Float,System.Globalization.CultureInfo.InvariantCulture,out float speed))Fn<SetFloat>("libvlc_media_player_set_rate")(player,speed);});
        seek.MouseDown+=(_,_)=>seeking=true;
        seek.MouseUp+=(_,_)=>{seeking=false;Safe(()=>{if(player!=IntPtr.Zero){long total=Fn<GetLong>("libvlc_media_player_get_length")(player);if(total>0)Fn<SetLong>("libvlc_media_player_set_time")(player,total*seek.Value/1000);}});};
        full.Click+=(_,_)=>{expanded=!expanded;full.Text=expanded?"Restaurar":"Ampliar";ApplyBounds();};
        close.Click+=(_,_)=>{var id=session;Stop();Notify(id,"closed");};
        form.Controls.Add(surface);surface.BringToFront();
        timer.Tick+=(_,_)=>Tick();
        form.Resize+=(_,_)=>ApplyBounds();
        form.FormClosed+=(_,_)=>Dispose();
        web.CoreWebView2.NavigationStarting+=(_,_)=>Stop();
        web.CoreWebView2.WebMessageReceived+=Message;
        timer.Start();
    }
    public async System.Threading.Tasks.Task EnableAsync()=>await web.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync("window.__clinicalVlcInline=1;window.__clinicalVlcStream=1;");
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr New(int argc,IntPtr argv);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr GetPtr(IntPtr p);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr NewMedia(IntPtr p,[MarshalAs(UnmanagedType.LPUTF8Str)] string path);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void MediaOption(IntPtr p,[MarshalAs(UnmanagedType.LPUTF8Str)] string option);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr Version();
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void VoidPtr(IntPtr p);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void SetPtr(IntPtr p,IntPtr value);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int GetInt(IntPtr p);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate long GetLong(IntPtr p);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void SetInt(IntPtr p,int value);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int SetIntResult(IntPtr p,int value);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void SetLong(IntPtr p,long value);
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int SetFloat(IntPtr p,float value);
    T Fn<T>(string name) where T:Delegate=>Marshal.GetDelegateForFunctionPointer<T>(NativeLibrary.GetExport(dll,name));
    void Load(string directory)
    {
        if(instance!=IntPtr.Zero)return;
        if(dll==IntPtr.Zero){
            Environment.SetEnvironmentVariable("VLC_PLUGIN_PATH",Path.Combine(directory,"plugins"));
            core=NativeLibrary.Load(Path.Combine(directory,"libvlccore.dll"));
            dll=NativeLibrary.Load(Path.Combine(directory,"libvlc.dll"));
        }
        if(!(Marshal.PtrToStringAnsi(Fn<Version>("libvlc_get_version")())??"").StartsWith("3."))throw new InvalidOperationException("Se requiere VLC 3");
        var args=new[]{"--ignore-config","--no-metadata-network-access","--no-video-title-show","--avcodec-hw=none","--no-sub-autodetect-file","--quiet"};
        var ptrs=new IntPtr[args.Length];IntPtr array=Marshal.AllocHGlobal(IntPtr.Size*args.Length);
        try{for(int i=0;i<args.Length;i++){ptrs[i]=Marshal.StringToCoTaskMemUTF8(args[i]);Marshal.WriteIntPtr(array,i*IntPtr.Size,ptrs[i]);}instance=Fn<New>("libvlc_new")(args.Length,array);}
        finally{foreach(var p in ptrs)if(p!=IntPtr.Zero)Marshal.FreeCoTaskMem(p);Marshal.FreeHGlobal(array);}
        if(instance==IntPtr.Zero)throw new InvalidOperationException("No se pudo iniciar VLC");
    }
    bool Trusted(string source)=>Uri.TryCreate(source,UriKind.Absolute,out var u)&&u.Scheme==origin.Scheme&&u.Host==origin.Host&&u.Port==origin.Port&&u.IsLoopback;
    async void Message(object? sender,CoreWebView2WebMessageReceivedEventArgs e)
    {
        if(disposed||!Trusted(e.Source))return;
        string id="";int operation=epoch;
        try{
            using var doc=JsonDocument.Parse(e.WebMessageAsJson);
            var x=doc.RootElement;
            if(!x.TryGetProperty("type",out var kind)||kind.GetString()!="clinical-vlc-inline")return;
            id=x.GetProperty("id").GetString()??"";
            if(!Regex.IsMatch(id,"^[a-f0-9]{32}$"))return;
            var action=x.GetProperty("action").GetString();
            if(action=="close"){if(id==session)Stop();return;}
            if(action=="layout"){if(id==session){lease=Environment.TickCount64;ReadBounds(x);ApplyBounds();}return;}
            if(action!="open")return;
            var ticket=x.GetProperty("ticket").GetString()??"";
            if(!Regex.IsMatch(ticket,"^[a-f0-9]{64}$"))return;
            Stop();operation=epoch;session=id;lease=Environment.TickCount64;ReadBounds(x);
            using var response=await http.PostAsync(new Uri(origin,"/api/clinical-vlc/consume/"+ticket),null);
            response.EnsureSuccessStatusCode();
            using var grant=JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            string relative=grant.RootElement.TryGetProperty("stream_path",out var stream)?stream.GetString()??"":"";
            bool progressive=Regex.IsMatch(relative,"^/api/clinical-vlc/stream/[a-f0-9]{64}$");
            string token=progressive?relative.Substring(relative.LastIndexOf('/')+1):"";
            if(disposed||operation!=epoch||session!=id){RevokeStream(token);return;}
            streamToken=token;
            string engine=grant.RootElement.GetProperty("engine").GetString()??"";
            if(!Path.IsPathFullyQualified(engine))throw new InvalidOperationException("Motor local no disponible");
            string path="";
            Uri? streamUri=null;
            if(progressive){
                streamUri=new Uri(origin,relative);
                if(!streamUri.IsLoopback||streamUri.Scheme!=origin.Scheme||streamUri.Host!=origin.Host||streamUri.Port!=origin.Port||!string.IsNullOrEmpty(streamUri.Query)||!string.IsNullOrEmpty(streamUri.Fragment))throw new InvalidOperationException("Origen de video no autorizado");
            }else{
                path=grant.RootElement.GetProperty("path").GetString()??"";
                if(!Path.IsPathFullyQualified(path)||Path.GetExtension(path).ToLowerInvariant()!=".mp4"||!File.Exists(path))throw new InvalidOperationException("Original local no disponible");
            }
            Load(engine);
            var media=progressive?Fn<NewMedia>("libvlc_media_new_location")(instance,streamUri!.AbsoluteUri):Fn<NewMedia>("libvlc_media_new_path")(instance,path);
            if(media==IntPtr.Zero)throw new InvalidOperationException("No se pudo abrir el MP4");
            try{
                if(progressive){
                    Fn<MediaOption>("libvlc_media_add_option")(media,":network-caching=1500");
                    Fn<MediaOption>("libvlc_media_add_option")(media,":http-proxy=");
                }
                player=Fn<GetPtr>("libvlc_media_player_new_from_media")(media);
            }finally{Fn<VoidPtr>("libvlc_media_release")(media);}
            if(player==IntPtr.Zero)throw new InvalidOperationException("No se pudo preparar el visor");
            ApplyBounds();surface.BringToFront();
            Fn<SetPtr>("libvlc_media_player_set_hwnd")(player,video.Handle);
            Fn<SetIntResult>("libvlc_audio_set_volume")(player,80);
            if(Fn<GetInt>("libvlc_media_player_play")(player)!=0)throw new InvalidOperationException("VLC rechazó la reproducción");
            announcedPlaying=false;Notify(id,"buffering");
        }catch{if(operation==epoch&&session==id){Stop();Notify(id,"error");}}
    }
    void ReadBounds(JsonElement x)
    {
        var d=x.GetProperty("rect");var scale=Math.Clamp(d.GetProperty("scale").GetDouble(),0.5,4);
        int N(string key)=>(int)Math.Clamp(Math.Round(d.GetProperty(key).GetDouble()*scale),-20000,20000);
        normal=new Rectangle(N("x"),N("y"),Math.Max(0,N("w")),Math.Max(0,N("h")));
    }
    void ApplyBounds()
    {
        if(disposed||session=="")return;
        var area=expanded?web.ClientRectangle:normal;
        var clipped=Rectangle.Intersect(web.ClientRectangle,area);
        if(clipped.Width<80||clipped.Height<90||clipped!=area||form.WindowState==FormWindowState.Minimized){surface.Visible=false;return;}
        surface.Bounds=new Rectangle(web.Left+area.X,web.Top+area.Y,area.Width,area.Height);
        surface.Visible=player!=IntPtr.Zero;surface.BringToFront();
    }
    void Notify(string id,string status){try{web.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(new{type="clinical-vlc-inline-status",id,status}));}catch{}}
    void Safe(Action work){try{work();}catch{var id=session;Stop();Notify(id,"error");}}
    void Tick()
    {
        if(session=="")return;
        if(Environment.TickCount64-lease>3500){var id=session;Stop();Notify(id,"closed");return;}
        if(player==IntPtr.Zero)return;
        Safe(()=>{
            int s=Fn<GetInt>("libvlc_media_player_get_state")(player);
            if(s==7){var id=session;Stop();Notify(id,"error");return;}
            if(s==3&&!announcedPlaying){announcedPlaying=true;Notify(session,"playing");}
            long t=Fn<GetLong>("libvlc_media_player_get_time")(player),l=Fn<GetLong>("libvlc_media_player_get_length")(player);
            if(l>0&&!seeking)seek.Value=(int)Math.Clamp(t*1000/l,0,1000);
            string F(long ms)=>TimeSpan.FromMilliseconds(Math.Max(0,ms)).ToString(@"mm\:ss");
            time.Text=(s==1||s==2)?"Cargando búfer…":F(t)+" / "+F(l);play.Text=s==3?"Pausa":"Reproducir";
        });
    }
    async void RevokeStream(string token)
    {
        if(string.IsNullOrEmpty(token))return;
        try{using var response=await http.PostAsync(new Uri(origin,"/api/clinical-vlc/revoke/"+token),null);}catch{}
    }
    void Stop()
    {
        epoch++;session="";expanded=false;surface.Visible=false;seeking=false;announcedPlaying=false;
        var previousToken=streamToken;streamToken="";RevokeStream(previousToken);
        if(player!=IntPtr.Zero){try{Fn<VoidPtr>("libvlc_media_player_stop")(player);}catch{}try{Fn<VoidPtr>("libvlc_media_player_release")(player);}catch{}player=IntPtr.Zero;}
    }
    public void Dispose()
    {
        if(disposed)return;Stop();disposed=true;timer.Stop();timer.Dispose();http.Dispose();
        try{if(instance!=IntPtr.Zero)Fn<VoidPtr>("libvlc_release")(instance);}catch{}
        instance=IntPtr.Zero;surface.Dispose();
    }
}
