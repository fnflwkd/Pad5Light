/* Read-only Windows USB observation for Pad5Light field diagnostics.
 * Only recognized outbound rumble candidates ever leave this process.
 * No USB handles, persistent trace configuration or ETL files. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <evntrace.h>
#include <evntcons.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static const GUID ucx = {0x36da592d,0xe43a,0x4e28,{0xaf,0x6f,0x4b,0xc5,0x7c,0x5a,0x11,0xe8}};
typedef struct { uint64_t controller, device; unsigned link; } Target;
static Target targets[64];
static unsigned target_count, output_count, dropped, transfers;
static int switch_mode;
static int xinput_mode;
static TRACEHANDLE reader;

/* UCX event 28/29 v0 manifest fields are packed, including its nested URB. */
static uint64_t number(const BYTE *p, unsigned width) {
    uint64_t value = 0;
    memcpy(&value, p, width);
    return value;
}
static unsigned target_id(uint64_t controller, uint64_t device, unsigned link) {
    unsigned i;
    for (i=0; i<target_count; ++i) {
        if (targets[i].controller==controller && targets[i].device==device && targets[i].link==link) return i+1;
    }
    if (target_count==64) return 0;
    targets[target_count++] = (Target){controller,device,link};
    return target_count;
}
static void WINAPI observe(EVENT_RECORD *r) {
    const EVENT_HEADER *h = &r->EventHeader;
    if (!IsEqualGUID(&h->ProviderId,&ucx) || h->EventDescriptor.Version ||
        (h->EventDescriptor.Id!=28 && h->EventDescriptor.Id!=29)) return;
    const unsigned w = (h->Flags & EVENT_HEADER_FLAG_32_BIT_HEADER) ? 4 : 8;
    const unsigned status = 19*w+16, data = status+6;
    const BYTE *p = (const BYTE *)r->UserData;
    if (!p || r->UserDataLength < data || number(p+5*w+2,2)!=9 ||
        number(p+5*w+4,4) || number(p+status,4) || (number(p+8*w+8,4)&1)) return;
    const unsigned n = (unsigned)number(p+status+4,2);
    const unsigned sent = (unsigned)number(p+8*w+12,4);
    if (n > r->UserDataLength-data || n>sent) return;
    ++transfers;
    const BYTE *b = p+data, *sig = NULL;
    unsigned len=0, link=0;
    char kind=0;
    if (switch_mode) {
        /* Bluetooth USB HCI ACL -> one L2CAP start fragment -> HIDP output. */
        if (n<19 || ((b[1]>>4)&3)==1 || number(b+2,2)+4!=sent ||
            number(b+4,2)+4!=number(b+2,2) || number(b+6,2)<0x40 ||
            (b[8]!=0xa2 && b[8]!=0x52) || (b[9]!=0x10 && b[9]!=1) || b[10]>15) return;
        link=(unsigned)number(b,2)&0xfff;
        kind='S'; sig=b+9; len=10;
    } else if (sent==8 && n==8 && b[0]==0 && b[1]==8 && b[2]==0 &&
               !b[5] && !b[6] && !b[7]) {
        kind='X'; sig=b+3; len=2;
    } else {
        if (xinput_mode) return;
        if (sent==33 && n==33 && !b[0]) ++b;
        else if (sent!=32 || n!=32) return;
        if (memcmp(b,"\x5a\xa5\x57\x1b\x98",5) || b[29] || b[30]) return;
        unsigned sum=0;
        for (unsigned i=2;i<31;++i) sum+=b[i];
        if ((BYTE)sum!=b[31]) return;
        kind='A'; sig=b; len=32;
    }
    unsigned id=target_id(number(p,w),number(p+w,w),link);
    if (!id || (!xinput_mode && output_count>=24000)) { ++dropped; return; }
    ++output_count;
    if (xinput_mode) {
        printf("X %lld %u %u %u\n", (long long)h->TimeStamp.QuadPart, id, sig[0], sig[1]);
        fflush(stdout);
        return;
    }
    char hex[65];
    for (unsigned i=0;i<len;++i) sprintf(hex+2*i,"%02x",sig[i]);
    /* ProcessTrace converts the default timestamp to UTC FILETIME. */
    printf("P %lld %u %c %s\n",(long long)(h->TimeStamp.QuadPart/10000-11644473600000LL),id,kind,hex);
}
static DWORD WINAPI consume(void *unused) {
    (void)unused;
    return ProcessTrace(&reader,1,NULL,NULL);
}
/* Version 2 publishes and flushes the clock before a callback can write X. */
static ULONG announce_ready(void) {
    if (xinput_mode) {
        LARGE_INTEGER frequency;
        if (!QueryPerformanceFrequency(&frequency) || frequency.QuadPart <= 0) return ERROR_INVALID_DATA;
        if (printf("READY %lld 2\n", (long long)frequency.QuadPart) < 0) return ERROR_WRITE_FAULT;
    } else if (puts("READY") == EOF) return ERROR_WRITE_FAULT;
    return fflush(stdout) == 0 ? ERROR_SUCCESS : ERROR_WRITE_FAULT;
}
/* Exercise both manifest pointer widths without starting a trace. */
static int self_test(void) {
    BYTE bytes[256]={0};
    EVENT_RECORD record={0};
    record.EventHeader.ProviderId=ucx;
    record.EventHeader.EventDescriptor.Id=28;
    record.UserData=bytes;
    for (unsigned w=4;w<=8;w+=4) {
        memset(bytes,0,sizeof(bytes));
        unsigned data=19*w+22;
        record.EventHeader.Flags=w==4 ? EVENT_HEADER_FLAG_32_BIT_HEADER : EVENT_HEADER_FLAG_64_BIT_HEADER;
        bytes[5*w+2]=9;
        switch_mode=0;
        bytes[8*w+12]=bytes[data-2]=8;
        memcpy(bytes+data,"\x00\x08\x00\x60\x40\x00\x00\x00",8);
        record.UserDataLength=(USHORT)(data+8);
        unsigned before=output_count;
        observe(&record);
        bytes[8*w+8]=1; observe(&record); bytes[8*w+8]=0;
        record.UserDataLength--; observe(&record);
        if (output_count!=before+1) return 1;
        xinput_mode=1;
        if (announce_ready()) return 1;
        record.UserDataLength++;
        record.EventHeader.TimeStamp.QuadPart=12345678;
        observe(&record);
        if (output_count!=before+2) return 1;
        bytes[8*w+12]=bytes[data-2]=32; record.UserDataLength=(USHORT)(data+32);
        BYTE *b=bytes+data;
        memset(b,0,32); memcpy(b,"\x5a\xa5\x57\x1b\x98",5);
        memset(b+5,128,24);
        for(unsigned i=2;i<31;++i) b[31]+=b[i];
        observe(&record);
        if (output_count!=before+2) return 1; /* XInput trace excludes grip HID reports. */
        xinput_mode=0;
        ++before;
        observe(&record); b[31]^=1; observe(&record);
        if (output_count!=before+2) return 1;
        switch_mode=1;
        memset(b,0,32); b[0]=2; b[2]=52; b[4]=48; b[6]=0x41; b[8]=0xa2; b[9]=0x10;
        bytes[8*w+12]=56; bytes[data-2]=19; record.UserDataLength=(USHORT)(data+19);
        observe(&record); b[8]=0xa1; observe(&record);
        if (output_count!=before+3) return 1;
    }
    return 0;
}
int main(int argc,char **argv) {
    if (argc==2 && !strcmp(argv[1],"--self-test")) return self_test();
    if (argc!=2 || (strcmp(argv[1],"switch") && strcmp(argv[1],"apex") && strcmp(argv[1],"xinput"))) return 2;
    switch_mode=!strcmp(argv[1],"switch");
    xinput_mode=!strcmp(argv[1],"xinput");
    struct { EVENT_TRACE_PROPERTIES props; WCHAR name[96]; } config = {0};
    WCHAR name[96];
    swprintf(name,96,L"Pad5Light-Rumble-%lu-%llu",GetCurrentProcessId(),GetTickCount64());
    config.props.Wnode.BufferSize=sizeof(config);
    config.props.Wnode.Flags=WNODE_FLAG_TRACED_GUID;
    config.props.Wnode.ClientContext=1;
    config.props.LogFileMode=EVENT_TRACE_REAL_TIME_MODE;
    config.props.BufferSize=64; config.props.MinimumBuffers=4; config.props.MaximumBuffers=32;
    config.props.FlushTimer=1; config.props.LoggerNameOffset=sizeof(EVENT_TRACE_PROPERTIES);
    TRACEHANDLE session=0;
    ULONG err=StartTraceW(&session,name,&config.props);
    if (err) { printf("E start %lu\n",err); return 1; }
    EVENT_TRACE_LOGFILEW log={0};
    log.LoggerName=name;
    log.ProcessTraceMode=PROCESS_TRACE_MODE_REAL_TIME|PROCESS_TRACE_MODE_EVENT_RECORD;
    if (xinput_mode) log.ProcessTraceMode |= PROCESS_TRACE_MODE_RAW_TIMESTAMP;
    log.EventRecordCallback=observe;
    reader=OpenTraceW(&log);
    HANDLE worker=NULL;
    int immediate_stop=0;
    if (reader==INVALID_PROCESSTRACE_HANDLE) err=GetLastError();
    if (!err) err=EnableTraceEx2(session,&ucx,EVENT_CONTROL_CODE_ENABLE_PROVIDER,
                                 TRACE_LEVEL_VERBOSE,0x80,0,0,NULL);
    if (!err) err=announce_ready();
    if (!err) {
        worker=CreateThread(NULL,0,consume,NULL,0,NULL);
        if (!worker) err=GetLastError();
    }
    if (!err) {
        ULONGLONG start=GetTickCount64();
        do {
            DWORD available=0;
            if (!PeekNamedPipe(GetStdHandle(STD_INPUT_HANDLE),NULL,0,NULL,&available,NULL) || available) {
                immediate_stop=GetTickCount64()-start<200;
                break;
            }
        } while (WaitForSingleObject(worker,100)==WAIT_TIMEOUT && (xinput_mode || GetTickCount64()-start<90000));
    }
    ULONG stopped=ControlTraceW(session,name,&config.props,EVENT_TRACE_CONTROL_STOP);
    if (stopped && reader!=INVALID_PROCESSTRACE_HANDLE) CloseTrace(reader);
    if (worker) {
        WaitForSingleObject(worker,INFINITE);
        DWORD result; GetExitCodeThread(worker,&result); CloseHandle(worker);
        /* An immediate EOF can stop the session before ProcessTrace attaches. */
        if (!err && result!=ERROR_SUCCESS && result!=ERROR_CANCELLED &&
            !(result==ERROR_WMI_INSTANCE_NOT_FOUND && immediate_stop && !transfers && !stopped)) err=result;
    }
    if (!stopped && reader!=INVALID_PROCESSTRACE_HANDLE) CloseTrace(reader);
    if (err || stopped) printf("E trace %lu\n",err ? err : stopped);
    printf("END %u %u %lu\n",transfers,dropped,config.props.EventsLost+config.props.RealTimeBuffersLost);
    return err || stopped ? 1 : 0;
}
