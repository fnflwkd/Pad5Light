// Independent WASAPI process-loopback adapter. No recording or device writes.
using System;
using System.IO;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
using System.Collections.Concurrent;

[StructLayout(LayoutKind.Sequential)] struct Activation { public int Type; public uint Pid; public int Mode; }
[StructLayout(LayoutKind.Explicit, Size=24)] struct Variant {
    [FieldOffset(0)] public ushort Type;
    [FieldOffset(8)] public uint Size;
    [FieldOffset(16)] public IntPtr Data;
}
[StructLayout(LayoutKind.Sequential, Pack=2)] struct Wave {
    public ushort Tag, Channels; public uint Rate, BytesPerSecond;
    public ushort Align, Bits, Extra, ValidBits; public uint Mask; public Guid SubFormat;
}
[ComImport, Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface AudioClient {
    [PreserveSig] int Initialize(int mode,uint flags,long duration,long period,ref Wave format,IntPtr session);
    [PreserveSig] int GetBufferSize(out uint size);
    [PreserveSig] int GetStreamLatency(out long value);
    [PreserveSig] int GetCurrentPadding(out uint value);
    [PreserveSig] int IsFormatSupported(int mode,IntPtr format,out IntPtr closest);
    [PreserveSig] int GetMixFormat(out IntPtr format);
    [PreserveSig] int GetDevicePeriod(out long normal,out long minimum);
    [PreserveSig] int Start(); [PreserveSig] int Stop(); [PreserveSig] int Reset();
    [PreserveSig] int SetEventHandle(IntPtr value);
    [PreserveSig] int GetService(ref Guid iid,[MarshalAs(UnmanagedType.IUnknown)] out object service);
}
[ComImport, Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface CaptureClient {
    [PreserveSig] int GetBuffer(out IntPtr data,out uint frames,out uint flags,out ulong device,out ulong qpc);
    [PreserveSig] int ReleaseBuffer(uint frames);
    [PreserveSig] int GetNextPacketSize(out uint frames);
}
[ComImport, Guid("72A22D78-CDE4-431d-B8CC-843A71199B6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface AsyncOperation {
    [PreserveSig] int GetActivateResult(out int result,[MarshalAs(UnmanagedType.IUnknown)] out object audio);
}
[ComVisible(true), Guid("41D949AB-9862-444a-80F6-C261334DA5EB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface Completion { [PreserveSig] int ActivateCompleted(AsyncOperation operation); }
[ComVisible(true), Guid("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface Agile { }
[ComVisible(true), ClassInterface(ClassInterfaceType.None)]
public class Completed : Completion, Agile {
    public readonly ManualResetEvent Done=new ManualResetEvent(false);
    public IntPtr Config;
    bool releaseOnCompletion;
    public object Audio; public int Result;
    void Release() {
        if(Config!=IntPtr.Zero) Marshal.FreeCoTaskMem(Config);
        Done.Dispose();
    }
    public void Close(bool pending) {
        // A timeout cannot cancel Windows' outstanding activation callback.
        lock(Done) {
            if(pending && !Done.WaitOne(0)) releaseOnCompletion=true;
            else Release();
        }
    }
    public int ActivateCompleted(AsyncOperation op) {
        try { int result; object audio; int hr=op.GetActivateResult(out result,out audio); Result=hr<0?hr:result; Audio=audio; }
        catch(Exception e) { Result=Marshal.GetHRForException(e); }
        finally {
            lock(Done) {
                Done.Set();
                if(releaseOnCompletion) Release();
            }
        }
        return 0;
    }
}

class Packet {
    const uint Discontinuity=1, Silent=2, TimestampError=4;
    public byte[] Data;
    public ulong FirstQpc100ns;
    public uint Flags, Frames;
    public double Entered, Returned;
    public long Sequence;

    public static Packet Read(CaptureClient capture, int align, ulong previous) {
        IntPtr data; uint n,flags; ulong position,qpc;
        double entered=(double)Stopwatch.GetTimestamp()/Stopwatch.Frequency;
        int hr=capture.GetBuffer(out data,out n,out flags,out position,out qpc);
        double returned=(double)Stopwatch.GetTimestamp()/Stopwatch.Frequency;
        if(hr<0) Marshal.ThrowExceptionForHR(hr);
        if(n==0) return null; // AUDCLNT_S_BUFFER_EMPTY leaves data and QPC undefined.
        try {
            if((flags&TimestampError)!=0) throw new InvalidDataException("AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR");
            // GetBuffer has already converted the first frame's QPC to 100 ns.
            if(qpc<=previous || qpc/10000000.0>returned)
                throw new InvalidDataException("Invalid first-frame QPC: "+qpc+" previous="+previous);
            byte[] bytes=new byte[checked((int)n*align)];
            if((flags&Silent)==0) {
                if(data==IntPtr.Zero) throw new InvalidDataException("Missing capture data");
                Marshal.Copy(data,bytes,0,bytes.Length);
            }
            return new Packet {Data=bytes,Frames=n,Flags=flags,FirstQpc100ns=qpc,
                               Entered=entered,Returned=returned};
        } finally {
            int released=capture.ReleaseBuffer(n);
            if(released<0) Marshal.ThrowExceptionForHR(released);
        }
    }

    public void Write(BinaryWriter output, long expected) {
        // DS5Q <idIdd>. If the bounded writer queue dropped a packet, mark
        // the first surviving packet so the reader discards any partial PCM.
        output.Write(Data.Length);
        output.Write(FirstQpc100ns/10000000.0);
        output.Write(Sequence==expected ? Flags : Flags|Discontinuity);
        output.Write(Entered);
        output.Write(Returned);
        output.Write(Data);
        output.Flush();
    }
}
class Program {
    [DllImport("Mmdevapi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern int ActivateAudioInterfaceAsync(string device,ref Guid iid,ref Variant activation,
        [MarshalAs(UnmanagedType.Interface)] Completion callback,out AsyncOperation operation);
    static volatile bool running=true; static string stage="activate call";
    static void Check(int hr) { if(hr<0) Marshal.ThrowExceptionForHR(hr); }
    static AudioClient Activate(uint pid) {
        var cb=new Completed(); var ap=new Activation { Type=1, Pid=pid, Mode=0 };
        AsyncOperation operation=null;
        bool pending=false;
        try {
            cb.Config=Marshal.AllocCoTaskMem(Marshal.SizeOf(ap)); Marshal.StructureToPtr(ap,cb.Config,false);
            var variant=new Variant { Type=65, Size=(uint)Marshal.SizeOf(ap), Data=cb.Config };
            Guid audioIID=typeof(AudioClient).GUID;
            Check(ActivateAudioInterfaceAsync("VAD\\Process_Loopback",ref audioIID,ref variant,cb,out operation));
            pending=true;
            if(!cb.Done.WaitOne(5000)) throw new TimeoutException("Activation timed out");
            pending=false;
            stage="activation result"; Check(cb.Result);
            return (AudioClient)cb.Audio;
        } finally {
            cb.Close(pending);
            GC.KeepAlive(operation);
        }
    }

    static void Run(Process target, ushort channels, double seconds, AutoResetEvent ready) {
        AudioClient audio=Activate((uint)target.Id);
        CaptureClient capture=null;
        try {
            Wave format=new Wave {Tag=65534,Channels=channels,Rate=48000,BytesPerSecond=(uint)(48000*channels*2),
                Align=(ushort)(channels*2),Bits=16,Extra=22,ValidBits=16,Mask=channels==8?0x63fu:channels==6?63u:3u,
                SubFormat=new Guid("00000001-0000-0010-8000-00aa00389b71")};
            stage="initialize"; Check(audio.Initialize(0,0x80060000,0,0,ref format,IntPtr.Zero));
            Guid captureIID=typeof(CaptureClient).GUID; object obj; Check(audio.GetService(ref captureIID,out obj));
            capture=(CaptureClient)obj;
            Check(audio.SetEventHandle(ready.SafeWaitHandle.DangerousGetHandle()));
            Capture(target,format,seconds,ready,audio,capture);
        } finally {
            // WASAPI may still signal ready until the stream has been released.
            if(capture!=null) Marshal.ReleaseComObject(capture);
            Marshal.ReleaseComObject(audio);
        }
    }

    static void Capture(Process target,Wave format,double seconds,AutoResetEvent ready,AudioClient audio,CaptureClient capture) {
        long drops=0, discontinuities=0, framesTotal=0, sequence=0;
        ulong previous=0;
        Exception writerError=null;
        using(var queue=new BlockingCollection<Packet>(8))
        using(var output=new BinaryWriter(Console.OpenStandardOutput())) {
            Thread writer=new Thread(delegate() {
                try {
                    long expected=0;
                    foreach(var packet in queue.GetConsumingEnumerable()) {
                        packet.Write(output,expected);
                        expected=packet.Sequence+1;
                    }
                } catch(Exception e) { writerError=e; running=false; }
            });
            writer.Start();
            bool started=false;
            try {
                stage="start"; Check(audio.Start());
                started=true;
                stage="header";
                output.Write(System.Text.Encoding.ASCII.GetBytes("DS5Q"));
                output.Write((int)format.Channels); output.Write(48000); output.Flush();
                Thread control=new Thread(delegate() { try { Console.ReadLine(); } catch(IOException) {} running=false; });
                control.IsBackground=true; control.Start();
                Console.Error.WriteLine("READY pid="+target.Id+" channels="+format.Channels+" rate=48000");
                stage="capture";
                var elapsed=Stopwatch.StartNew();
                while(running && (seconds<=0 || elapsed.Elapsed.TotalSeconds<seconds)) {
                    ready.WaitOne(100);
                    if(!running) break;
                    if(target.HasExited) { Console.Error.WriteLine("TARGET_EXITED"); break; }
                    uint pending;
                    Check(capture.GetNextPacketSize(out pending));
                    while(pending>0 && running) {
                        Packet packet=Packet.Read(capture,format.Align,previous);
                        if(packet==null) break;
                        previous=packet.FirstQpc100ns;
                        if((packet.Flags&1)!=0) discontinuities++;
                        packet.Sequence=sequence++;
                        if(!queue.TryAdd(packet)) {
                            Packet removed;
                            if(queue.TryTake(out removed)) drops++;
                            queue.Add(packet);
                        }
                        framesTotal+=packet.Frames;
                        Check(capture.GetNextPacketSize(out pending));
                    }
                }
            } finally {
                try { if(started) Check(audio.Stop()); }
                finally {
                    queue.CompleteAdding();
                    writer.Join();
                }
            }
            if(writerError!=null) throw new IOException("Capture pipe write failed",writerError);
        }
        Console.Error.WriteLine("STOP frames="+framesTotal+" drops="+drops+" discontinuities="+discontinuities);
    }

    [MTAThread] static int Main(string[] args) {
        try {
            if(args.Length<2) throw new ArgumentException("Usage: ProcessCapture PID channels [seconds]");
            int pid=int.Parse(args[0]); ushort channels=ushort.Parse(args[1]);
            if(channels!=2 && channels!=6 && channels!=8) throw new ArgumentException("channels must be 2, 6 or 8");
            double seconds=args.Length>2?double.Parse(args[2],System.Globalization.CultureInfo.InvariantCulture):0;
            if(!Stopwatch.IsHighResolution) throw new NotSupportedException("QPC unavailable");
            using(var target=Process.GetProcessById(pid))
            using(var ready=new AutoResetEvent(false))
                Run(target,channels,seconds,ready);
            return 0;
        } catch(Exception e) { Console.Error.WriteLine("ERROR "+stage+" 0x"+Marshal.GetHRForException(e).ToString("X8")+" "+e.Message); return 1; }
        finally { running=false; }
    }
}

