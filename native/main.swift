// SPDX-License-Identifier: GPL-3.0-or-later
import Foundation
import AppKit
import AVFoundation
import Security
import CoreAudio
import AudioToolbox
import CoreMedia

typealias J = [String:Any]
let queue = DispatchQueue(label:"hal.voice.events")
func line(_ obj: J) {
    guard let d = try? JSONSerialization.data(withJSONObject: obj), let txt = String(data:d,encoding:.utf8) else { return }
    FileHandle.standardOutput.write(Data((txt+"\n").utf8))
}
func parse(_ text:String)->J? { guard let d=text.data(using:.utf8) else{return nil}; return (try? JSONSerialization.jsonObject(with:d)) as? J }
func property(_ selector: AudioObjectPropertySelector, _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress {
    return AudioObjectPropertyAddress(mSelector:selector,mScope:scope,mElement:kAudioObjectPropertyElementMain)
}
func deviceString(_ id:AudioDeviceID,_ selector:AudioObjectPropertySelector)->String? {
    var a=property(selector);var value:CFString?;var n=UInt32(MemoryLayout<CFString?>.size)
    guard AudioObjectGetPropertyData(id,&a,0,nil,&n,&value)==noErr else{return nil}
    return value.map{$0 as String}
}
func deviceIDs()->[AudioDeviceID] {
    var a=property(kAudioHardwarePropertyDevices);var n:UInt32=0
    guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject),&a,0,nil,&n)==noErr,n>0 else{return []}
    var ids=[AudioDeviceID](repeating:0,count:Int(n)/MemoryLayout<AudioDeviceID>.size)
    let r=ids.withUnsafeMutableBytes{AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject),&a,0,nil,&n,$0.baseAddress!)}
    return r==noErr ? ids : []
}
func hasDirection(_ id:AudioDeviceID,_ scope:AudioObjectPropertyScope)->Bool {
    var a=property(kAudioDevicePropertyStreams,scope);var n:UInt32=0
    return AudioObjectGetPropertyDataSize(id,&a,0,nil,&n)==noErr && n>0
}
func defaultDevice(_ selector:AudioObjectPropertySelector)->AudioDeviceID {
    var a=property(selector);var value:AudioDeviceID=0;var n=UInt32(MemoryLayout<AudioDeviceID>.size)
    _=AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject),&a,0,nil,&n,&value)
    return value
}
func devices()->J {
    var ins=[J](),outs=[J]()
    let di=defaultDevice(kAudioHardwarePropertyDefaultInputDevice),dout=defaultDevice(kAudioHardwarePropertyDefaultOutputDevice)
    for id in deviceIDs() {
        guard let uid=deviceString(id,kAudioDevicePropertyDeviceUID),let name=deviceString(id,kAudioObjectPropertyName) else{continue}
        if hasDirection(id,kAudioDevicePropertyScopeInput){ins.append(["uid":uid,"name":name,"default":id==di])}
        if hasDirection(id,kAudioDevicePropertyScopeOutput){outs.append(["uid":uid,"name":name,"default":id==dout])}
    }
    return ["input":ins,"output":outs]
}
func deviceID(_ uid:String,_ input:Bool)->AudioDeviceID? {
    if uid=="SYSTEM" {return nil}
    let scope=input ? kAudioDevicePropertyScopeInput : kAudioDevicePropertyScopeOutput
    return deviceIDs().first{deviceString($0,kAudioDevicePropertyDeviceUID)==uid && hasDirection($0,scope)}
}
func unitDevice(_ node:AVAudioIONode)->AudioDeviceID? {
    guard let unit=node.audioUnit else{return nil}
    var id:AudioDeviceID=0;var n=UInt32(MemoryLayout<AudioDeviceID>.size)
    guard AudioUnitGetProperty(unit,kAudioOutputUnitProperty_CurrentDevice,kAudioUnitScope_Global,0,&id,&n)==noErr else{return nil}
    return id
}
func setDevice(_ node:AVAudioIONode,_ id:AudioDeviceID)->Bool {
    guard let unit=node.audioUnit else{return false}
    var value=id
    return AudioUnitSetProperty(unit,kAudioOutputUnitProperty_CurrentDevice,kAudioUnitScope_Global,0,&value,UInt32(MemoryLayout<AudioDeviceID>.size))==noErr
}
func waveFile(_ pcm:Data)->Data {
    // Encode uncompressed little-endian 24 kHz mono in an ordinary WAV container.
    var result=Data()
    func ascii(_ s:String){result.append(Data(s.utf8))}
    func u32(_ n:UInt32){var v=n.littleEndian;withUnsafeBytes(of:&v){result.append(contentsOf:$0)}}
    func u16(_ n:UInt16){var v=n.littleEndian;withUnsafeBytes(of:&v){result.append(contentsOf:$0)}}
    ascii("RIFF");u32(UInt32(pcm.count)+36);ascii("WAVEfmt ");u32(16);u16(1);u16(1);u32(24000);u32(48000);u16(2);u16(16);ascii("data");u32(UInt32(pcm.count));result.append(pcm)
    return result
}
final class SoundCompletion:NSObject,NSSoundDelegate {
    var result:Bool?
    func sound(_ sound:NSSound,didFinishPlaying flag:Bool) {result=flag}
}
if let index=CommandLine.arguments.firstIndex(of:"--play-pcm"),CommandLine.arguments.count>index+1 {
    let uid=CommandLine.arguments[index+1]
    let raw=FileHandle.standardInput.readDataToEndOfFile()
    guard !raw.isEmpty,raw.count%2==0,let sound=NSSound(data:waveFile(raw)) else{exit(2)}
    let delegate=SoundCompletion()
    sound.delegate=delegate
    sound.volume=CommandLine.arguments.contains("--silent") ? 0:0.65
    if uid != "SYSTEM" {sound.playbackDeviceIdentifier=uid}
    guard sound.play() else{exit(3)}
    let started=Date()
    let deadline=started.addingTimeInterval(sound.duration+4)
    while delegate.result==nil && Date()<deadline {
        RunLoop.current.run(until:Date().addingTimeInterval(0.02))
    }
    guard delegate.result == true,Date().timeIntervalSince(started)>=max(0,sound.duration-0.15) else{sound.stop();exit(4)}
    exit(0)
}
if CommandLine.arguments.contains("--devices") { line(devices());exit(0) }
let pcm = AVAudioFormat(commonFormat:.pcmFormatInt16,sampleRate:24000,channels:1,interleaved:true)!
var ws:URLSessionWebSocketTask?
var ready=false, ended=false, micRunning=false
var inputUID="SYSTEM",outputUID="SYSTEM"
var speakingUntil=Date.distantPast
var localTest=false
var playedFrames=0
var speakerStarted=false
var speakerData=Data()
var speakerProcess:Process?
var responseActive=false
var ignoringReply=false
var speakerGeneration=0
var maxMicPeak:Float=0
var maxHardwareDB:Float = -160
var queuedFrames=0
var nativeMicDB:Float = -160
var pending=Set<String>()
var settled=Set<String>()
var converter:AVAudioConverter?
var audioFrames:Int=0
var lastMeter = Date.distantPast
var inputPackets = 0
var meterPeak:Float = 0
func end(_ reason:String) {
    if ended {return}; ended=true; ready=false
    line(["type":"status","message":reason])
    if micRunning {captureSession.stopRunning();micRunning=false}
    if let player=speakerProcess,player.isRunning{player.terminate()}
    ws?.cancel(with:.normalClosure,reason:nil)
    exit(0)
}
func send(_ obj:J) {
    guard !ended,let w=ws,let data=try? JSONSerialization.data(withJSONObject:obj),let text=String(data:data,encoding:.utf8) else{return}
    w.send(.string(text)){ err in if err != nil {queue.async {end("Voice connection lost.")}} }
}
func b64pcm(_ buffer:AVAudioPCMBuffer)->(String,Float)? {
    guard let cv=converter else{return nil}
    let length=AVAudioFrameCount(ceil(Double(buffer.frameLength)*24000/buffer.format.sampleRate)+16)
    guard let out=AVAudioPCMBuffer(pcmFormat:pcm,frameCapacity:length) else{return nil}
    var supplied=false
    var err:NSError?
    let result=cv.convert(to:out,error:&err){_,status in
        if supplied {status.pointee = .noDataNow;return nil}
        supplied=true;status.pointee = .haveData;return buffer
    }
    guard result != .error, out.frameLength>0,let raw=out.int16ChannelData?[0] else{return nil}
    var peak:Float=0
    for i in 0..<Int(out.frameLength) { peak=max(peak,abs(Float(raw[i]))/32768) }
    return (Data(bytes:raw,count:Int(out.frameLength)*2).base64EncodedString(),peak)
}
let captureSession=AVCaptureSession()
let captureQueue=DispatchQueue(label:"hal.voice.capture")
let captureOutput=AVCaptureAudioDataOutput()
var captureDelegate:CaptureDelegate?
var captureFormat:AVAudioFormat?
var speakerEngine=AVAudioEngine()
var speakerPlayer=AVAudioPlayerNode()
let speakerFormat=AVAudioFormat(commonFormat:.pcmFormatFloat32,sampleRate:24000,channels:2,interleaved:false)!
func speakerBuffer(_ data:Data)->AVAudioPCMBuffer? {
    let count=data.count/2
    guard count>0,let buffer=AVAudioPCMBuffer(pcmFormat:speakerFormat,frameCapacity:AVAudioFrameCount(count)),let channels=buffer.floatChannelData else{return nil}
    buffer.frameLength=AVAudioFrameCount(count)
    data.withUnsafeBytes{(raw:UnsafeRawBufferPointer) in
        for i in 0..<count {
            let bits=UInt16(raw[2*i]) | (UInt16(raw[2*i+1]) << 8)
            let v=Float(Int16(bitPattern:bits))/32768
            channels[0][i]=v
            channels[1][i]=v
        }
    }
    return buffer
}
func setupSpeaker()->Bool {
    speakerPlayer.stop();speakerEngine.stop()
    speakerEngine=AVAudioEngine()
    speakerPlayer=AVAudioPlayerNode()
    let output=speakerEngine.outputNode
    if outputUID != "SYSTEM" {
        guard let id=deviceID(outputUID,false),setDevice(output,id) else{return false}
    }
    // The player uses normalized Float32. The mixer performs sample-rate/channel conversion
    // to match the actual hardware, e.g. a 48 kHz multichannel studio interface.
    speakerEngine.attach(speakerPlayer)
    speakerEngine.connect(speakerPlayer,to:speakerEngine.mainMixerNode,format:speakerFormat)
    speakerEngine.mainMixerNode.outputVolume=0.60
    do {
        speakerEngine.prepare()
        try speakerEngine.start()
        return true
    } catch {
        line(["type":"status","message":"Speaker engine error: "+String((error as NSError).code)])
        return false
    }
}
func micDevice(_ uid:String)->AVCaptureDevice? {
    let list=AVCaptureDevice.devices(for:.audio)
    if uid=="SYSTEM" {return AVCaptureDevice.default(for:.audio)}
    if let byID=list.first(where:{$0.uniqueID==uid}){return byID}
    // Some USB devices have a different AVCapture identifier than the HAL UID.
    if let id=deviceID(uid,true), let name=deviceString(id,kAudioObjectPropertyName) {
        let matches=list.filter{$0.localizedName==name}
        if matches.count==1{return matches[0]}
    }
    return nil
}
// Read the actual CoreMedia-owned bytes rather than copying into an AVAudioPCMBuffer
// and asking a stateful converter to process the device-native layout.
func decodePCM(_ sample:CMSampleBuffer)->([Float],Double)? {
    guard let fmt=CMSampleBufferGetFormatDescription(sample),
          let asbd=CMAudioFormatDescriptionGetStreamBasicDescription(fmt)?.pointee,
          asbd.mFormatID == kAudioFormatLinearPCM else{return nil}
    let n=CMSampleBufferGetNumSamples(sample)
    let flags=asbd.mFormatFlags, bits=Int(asbd.mBitsPerChannel), stride=Int(asbd.mBytesPerFrame)
    let big=(flags & kAudioFormatFlagIsBigEndian) != 0
    let floating=(flags & kAudioFormatFlagIsFloat) != 0
    let signed=(flags & kAudioFormatFlagIsSignedInteger) != 0
    let planar=(flags & kAudioFormatFlagIsNonInterleaved) != 0
    let channels=max(1,Int(asbd.mChannelsPerFrame))
    let width=planar ? stride : stride/channels
    guard n>0,asbd.mSampleRate>0,stride>0,width>=2,width<=8, (floating && (bits==32 || bits==64)) || (signed && [16,24,32].contains(bits)) else{return nil}
    var size=0
    _=CMSampleBufferGetAudioBufferListWithRetainedBlockBuffer(sample,bufferListSizeNeededOut:&size,bufferListOut:nil,bufferListSize:0,blockBufferAllocator:nil,blockBufferMemoryAllocator:nil,flags:0,blockBufferOut:nil)
    guard size>=MemoryLayout<AudioBufferList>.size else{return nil}
    let raw=UnsafeMutableRawPointer.allocate(byteCount:size,alignment:16)
    defer{raw.deallocate()}
    let list=raw.bindMemory(to:AudioBufferList.self,capacity:1)
    var retained:CMBlockBuffer?
    guard CMSampleBufferGetAudioBufferListWithRetainedBlockBuffer(sample,bufferListSizeNeededOut:nil,bufferListOut:list,bufferListSize:size,blockBufferAllocator:nil,blockBufferMemoryAllocator:nil,flags:UInt32(kCMSampleBufferFlag_AudioBufferList_Assure16ByteAlignment),blockBufferOut:&retained)==noErr else{return nil}
    var best=[Float](),bestEnergy:Double = -1
    withExtendedLifetime(retained) {
        for buffer in UnsafeMutableAudioBufferListPointer(list) {
            guard let bytes=buffer.mData?.assumingMemoryBound(to:UInt8.self) else{continue}
            let bc=max(1,Int(buffer.mNumberChannels)), perFrame=width*bc
            guard Int(buffer.mDataByteSize)>=n*perFrame else{continue}
            for c in 0..<bc {
                var samples=[Float]();samples.reserveCapacity(n);var energy:Double=0
                for f in 0..<n {
                    let base=f*perFrame+c*width
                    var u:UInt64=0
                    for j in 0..<width {u |= UInt64(bytes[base+j]) << (8*(big ? width-1-j : j))}
                    let v:Float
                    if floating {v = bits==32 ? Float(bitPattern:UInt32(u)) : Float(Double(bitPattern:u))}
                    else {
                        if (flags & kAudioFormatFlagIsAlignedHigh) != 0 && width*8>bits {u >>= width*8-bits}
                        let mask=(UInt64(1)<<bits)-1
                        let value=Int64(u & mask)
                        let sign=Int64(1)<<(bits-1)
                        v=Float(value>=sign ? value-(Int64(1)<<bits) : value)/Float(sign)
                    }
                    let clean=v.isFinite ? max(-1,min(1,v)):0
                    samples.append(clean);energy+=Double(clean*clean)
                }
                if energy>bestEnergy{bestEnergy=energy;best=samples}
            }
        }
    }
    return best.isEmpty ? nil:(best,asbd.mSampleRate)
}
func resampleVoice(_ samples:[Float],_ rate:Double)->(String,Float) {
    let n=max(1,Int((Double(samples.count)*24000/rate).rounded()))
    var result=Data(capacity:n*2);var peak:Float=0
    let step=rate/24000
    for i in 0..<n {
        let pos=Double(i)*step
        let j=min(samples.count-1,Int(pos)),k=min(samples.count-1,j+1)
        let t=Float(pos-Double(j))
        // Integrate adjacent samples when downsampling; interpolate when upsampling.
        let v:Float = step>=1.99 && step<=2.01 ? (samples[j]+samples[k])/2 : samples[j]*(1-t)+samples[k]*t
        let clamped=max(-1,min(32767.0/32768,v));peak=max(peak,abs(clamped))
        var x=Int16(clamped*32768).littleEndian
        withUnsafeBytes(of:&x){result.append(contentsOf:$0)}
    }
    return (result.base64EncodedString(),peak)
}
class CaptureDelegate:NSObject,AVCaptureAudioDataOutputSampleBufferDelegate {
    func captureOutput(_ output:AVCaptureOutput,didOutput sample:CMSampleBuffer,from connection:AVCaptureConnection) {
        let channelDB=connection.audioChannels.map{$0.peakHoldLevel}.filter{$0.isFinite}.max() ?? -160
        guard let (raw,rate)=decodePCM(sample) else {
            queue.async { if !ended {end("Microphone PCM format unavailable.")} }
            return
        }
        let (b64,peak)=resampleVoice(raw,rate)
        let rawPeak=raw.map{abs($0)}.max() ?? 0
        queue.async {
            inputPackets += 1
            meterPeak=max(meterPeak,peak)
            maxMicPeak=max(maxMicPeak,peak)
            maxHardwareDB=max(maxHardwareDB,channelDB)
            nativeMicDB=max(nativeMicDB,channelDB)
            if Date().timeIntervalSince(lastMeter)>=0.35 {
                line(["type":"meter","peak":meterPeak,"native_db":nativeMicDB,"raw_peak":rawPeak,"packets":inputPackets,"max_peak":maxMicPeak,"max_hw_db":maxHardwareDB])
                meterPeak=0;nativeMicDB = -160;lastMeter=Date()
            }
            guard ready,!ended,!localTest,!speakerStarted,speakerData.isEmpty,Date()>speakingUntil else{return}
            send(["type":"input_audio_buffer.append","audio":b64])
        }
    }
}
func enableMicrophone() {
    let start = { queue.async {
        guard !ended else{return}
        do {
            guard let device=micDevice(inputUID) else{end("Microphone unavailable to capture. Refresh devices.");return}
            let input=try AVCaptureDeviceInput(device:device)
            guard captureSession.canAddInput(input),captureSession.canAddOutput(captureOutput) else{end("Could not configure microphone capture.");return}

            let delegate=CaptureDelegate();captureDelegate=delegate
            captureSession.beginConfiguration();captureSession.addInput(input)
            captureOutput.audioSettings=[AVFormatIDKey:kAudioFormatLinearPCM,AVLinearPCMBitDepthKey:16,AVLinearPCMIsFloatKey:false,AVLinearPCMIsBigEndianKey:false,AVLinearPCMIsNonInterleaved:false]
            captureOutput.setSampleBufferDelegate(delegate,queue:captureQueue)
            captureSession.addOutput(captureOutput);captureSession.commitConfiguration()
            captureSession.startRunning()
            guard captureSession.isRunning else{end("Microphone capture did not start.");return}
            micRunning=true;ready=true
            line(["type":"status","message":localTest ? "Local hardware test: speak after tone" : "Listening"])
            if localTest {
                var tone=Data()
                for i in 0..<12000 {
                    let envelope=min(1.0,Double(i)/300,Double(11999-i)/300)
                    let v=Int16(32767*0.10*envelope*sin(2*Double.pi*700*Double(i)/24000))
                    var sample=v.littleEndian;withUnsafeBytes(of:&sample){tone.append(contentsOf:$0)}
                }
                for i in stride(from:0,to:tone.count,by:960) {play(tone.subdata(in:i..<min(i+960,tone.count)).base64EncodedString())}
                startSpeaker()
                queue.asyncAfter(deadline:.now()+8){end(String(format:"Test: mic peak %.1f dBFS, played %.2fs",20*log10(max(maxMicPeak,0.00000001)),Double(playedFrames)/24000))}
            }
        } catch {end("Could not open microphone: "+String((error as NSError).code))}
    }}
    switch AVCaptureDevice.authorizationStatus(for:.audio) {
    case .authorized: start()
    case .notDetermined: AVCaptureDevice.requestAccess(for:.audio){allowed in if allowed{start()}else{queue.async{end("Microphone permission denied.")}}}
    default:end("Microphone permission denied. Check Privacy & Security.")
    }
}
func startSpeaker() {
    guard !speakerData.isEmpty,!ended else{return}
    let data=speakerData;speakerData=Data()
    let frames=data.count/2
    guard frames>0,data.count%2==0 else{line(["type":"status","message":"Invalid speech PCM data"]);return}
    speakerGeneration+=1
    let generation=speakerGeneration
    if let old=speakerProcess,old.isRunning{old.terminate()}
    let player=Process(),pipe=Pipe()
    player.executableURL=URL(fileURLWithPath:CommandLine.arguments[0])
    player.arguments=["--play-pcm",outputUID]
    player.standardInput=pipe
    player.standardOutput=FileHandle.nullDevice
    player.standardError=FileHandle.nullDevice
    player.terminationHandler={p in queue.async{
        guard generation==speakerGeneration,!ended else{return}
        speakerStarted=false;speakerProcess=nil;speakingUntil=Date().addingTimeInterval(0.25)
        if p.terminationStatus==0 {
            playedFrames+=frames;line(["type":"played_audio","frames":playedFrames])
            if !localTest {line(["type":"status","message":"Listening"])}
        } else {line(["type":"status","message":"Speaker playback error: "+String(p.terminationStatus)])}
    }}
    do {try player.run()} catch {line(["type":"status","message":"Could not start native sound player"]);return}
    speakerProcess=player;speakerStarted=true
    speakingUntil=Date().addingTimeInterval(Double(frames)/24000+0.25)
    if !localTest {line(["type":"status","message":"Speaking"])}
    DispatchQueue.global(qos:.userInitiated).async {
        // No key, conversation data or temporary file is present in the child arguments.
        do {try pipe.fileHandleForWriting.write(contentsOf:data)} catch {}
        try? pipe.fileHandleForWriting.close()
    }
}
func play(_ b64:String) {
    guard let data=Data(base64Encoded:b64),data.count>=2,micRunning,!ignoringReply else{return}
    speakerData.append(data)
    let frames=data.count/2
    queuedFrames+=frames;audioFrames+=frames
    if audioFrames == frames || audioFrames % 12000 < frames {line(["type":"output_audio","frames":audioFrames])}
}
func process(_ event:J, config:J) {
    let type=event["type"] as? String ?? ""
    switch type {
    case "session.created":send(["type":"session.update","session":config])
    case "session.updated":if !micRunning {enableMicrophone()}
    case "input_audio_buffer.speech_started":line(["type":"status","message":"Hearing you"])
    case "input_audio_buffer.speech_stopped":line(["type":"status","message":"Thinking"])
    case "response.created":responseActive=true;ignoringReply=false
    case "response.output_audio.delta","response.audio.delta":if let d=event["delta"] as? String{play(d)}
    case "response.output_audio_transcript.done","response.audio_transcript.done":
        if let t=event["transcript"] as? String{line(["type":"transcript","message":t])}
    case "response.done":
        responseActive=false
        guard let response=event["response"] as? J, response["status"] as? String == "completed",!ignoringReply else {speakerData=Data();line(["type":"status","message":"Response interrupted"]);return}
        startSpeaker()
        let items=response["output"] as? [J] ?? []
        var calls:[J]=[]
        for item in items {
            if item["type"] as? String == "function_call",let id=item["call_id"] as? String,let name=item["name"] as? String,let args=item["arguments"] as? String,let data=parse(args),!settled.contains(id),!pending.contains(id){
                pending.insert(id);calls.append(["type":"tool","id":id,"data":["action":name,"args":data]])
            }
        }
        for call in calls{line(call)}
        if calls.isEmpty && !speakerStarted {line(["type":"status","message":"Listening"])}
    case "error":
        // Report only provider code/type, never raw error detail containing secrets.
        let err=event["error"] as? J ?? [:];let code=err["code"] as? String ?? "API error"
        end("OpenAI: "+code)
    default:break
    }
}
func receive(_ config:J) {
    ws?.receive { result in queue.async {
        guard !ended else{return}
        switch result {
        case .success(let msg):
            switch msg {case .string(let t): if let event=parse(t){process(event,config:config)}
            case .data(let d):if let t=String(data:d,encoding:.utf8),let event=parse(t){process(event,config:config)}
            @unknown default:break}
            if !ended {receive(config)}
        case .failure: end("Could not establish or maintain OpenAI connection.")
        }
    }}
}
if CommandLine.arguments.contains("--capture-devices") {
    let list=AVCaptureDevice.devices(for:.audio)
    line(["capture_names":list.map{$0.localizedName},"matched":devices()["input"].flatMap{ $0 as? [J] }?.map{d in ["name":d["name"] as? String ?? "", "matches":micDevice(d["uid"] as? String ?? "") != nil]} ?? []])
    exit(0)
}
if CommandLine.arguments.contains("--self-test") {
    let d=Data([0,0,0,64,0,128,255,127])
    assert(d.base64EncodedString()=="AAAAQACA/38=")
    assert(pcm.sampleRate==24000 && pcm.channelCount==1)
    var assembled=Data()
    assembled.append(d.prefix(4));assembled.append(d.suffix(4))
    assert(assembled==d)
    let wav=waveFile(assembled);assert(wav.count==44+assembled.count && wav.suffix(assembled.count)==assembled)
    assert(NSSound(data:wav) != nil)
    let stereo=speakerBuffer(assembled)!
    assert(stereo.frameLength==4)
    let ch=stereo.floatChannelData!
    assert(ch[0][0]==0 && ch[0][1]==0.5 && ch[0][2] == -1 && ch[1][2] == -1 && ch[1][3] > 0.99)
    // Exercise actual resampling with a known nonzero 48 kHz stereo input.
    let src=AVAudioFormat(standardFormatWithSampleRate:48000,channels:2)!
    let b=AVAudioPCMBuffer(pcmFormat:src,frameCapacity:4800)!
    b.frameLength=4800
    for i in 0..<4800 {let v=Float(0.2*sin(2*Double.pi*700*Double(i)/48000));b.floatChannelData![0][i]=v;b.floatChannelData![1][i]=v}
    converter=AVAudioConverter(from:src,to:pcm)
    let result=b64pcm(b)!
    assert(result.1 > 0.1 && result.1 < 0.35)
    let sixteen=(0..<1600).map{Float(0.2*sin(2*Double.pi*700*Double($0)/16000))}
    let r16=resampleVoice(sixteen,16000)
    assert(Data(base64Encoded:r16.0)!.count==4800 && r16.1>0.18 && r16.1<=0.21)
    let fortyEight=(0..<4800).map{Float(0.2*sin(2*Double.pi*700*Double($0)/48000))}
    let r48=resampleVoice(fortyEight,48000)
    assert(Data(base64Encoded:r48.0)!.count==4800 && r48.1>0.18 && r48.1<=0.21)
    // Validate the CoreMedia extraction on actual packed interleaved 16-bit samples.
    var asbd=AudioStreamBasicDescription(mSampleRate:16000,mFormatID:kAudioFormatLinearPCM,mFormatFlags:kLinearPCMFormatFlagIsSignedInteger|kLinearPCMFormatFlagIsPacked,mBytesPerPacket:4,mFramesPerPacket:1,mBytesPerFrame:4,mChannelsPerFrame:2,mBitsPerChannel:16,mReserved:0)
    var fd:CMAudioFormatDescription?
    assert(CMAudioFormatDescriptionCreate(allocator:kCFAllocatorDefault,asbd:&asbd,layoutSize:0,layout:nil,magicCookieSize:0,magicCookie:nil,extensions:nil,formatDescriptionOut:&fd)==noErr)
    var db:CMSampleBuffer?
    var bytes=[Int16]()
    for v in sixteen {bytes.append(Int16(v*32768));bytes.append(0)}
    var timing=CMSampleTimingInfo(duration:CMTime(value:1,timescale:16000),presentationTimeStamp:.zero,decodeTimeStamp:.invalid)
    var sampleSize=4
    assert(CMSampleBufferCreate(allocator:kCFAllocatorDefault,dataBuffer:nil,dataReady:false,makeDataReadyCallback:nil,refcon:nil,formatDescription:fd,sampleCount:1600,sampleTimingEntryCount:1,sampleTimingArray:&timing,sampleSizeEntryCount:1,sampleSizeArray:&sampleSize,sampleBufferOut:&db)==noErr)
    let status=bytes.withUnsafeMutableBytes{ptr->OSStatus in
        var abl=AudioBufferList(mNumberBuffers:1,mBuffers:AudioBuffer(mNumberChannels:2,mDataByteSize:UInt32(ptr.count),mData:ptr.baseAddress))
        return CMSampleBufferSetDataBufferFromAudioBufferList(db!,blockBufferAllocator:kCFAllocatorDefault,blockBufferMemoryAllocator:kCFAllocatorDefault,flags:0,bufferList:&abl)
    }
    assert(status==noErr)
    assert(CMSampleBufferSetDataReady(db!)==noErr)
    let decoded=decodePCM(db!)!
    assert(decoded.0.count==1600 && decoded.1==16000 && decoded.0.map{abs($0)}.max()!>0.19)
    line(["type":"status","message":"CoreMedia capture, 16/48 kHz voice resampling, stereo playback tests passed","input_peak":r16.1])
    exit(0)
}
guard let first=readLine(),let input=parse(first) else{line(["type":"status","message":"Missing configuration"]);exit(1)}
if input["local_test"] as? Bool==true {
    localTest=true;inputUID=(input["input_device"] as? String) ?? "SYSTEM";outputUID=(input["output_device"] as? String) ?? "SYSTEM"
    enableMicrophone()
    queue.asyncAfter(deadline:.now()+15){end("Local hardware test timed out")}
    DispatchQueue.global().async {while let lineInput=readLine(){if parse(lineInput)?["type"] as? String=="stop"{queue.async{end("Stopped")};return}};queue.async{end("Blender disconnected")}}
    dispatchMain()
}
guard let key=input["key"] as? String,!key.isEmpty,let config=input["config"] as? J else{line(["type":"status","message":"Missing key or configuration"]);exit(1)}
inputUID=(input["input_device"] as? String) ?? "SYSTEM"
outputUID=(input["output_device"] as? String) ?? "SYSTEM"
var request=URLRequest(url:URL(string:"wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1")!)
request.addValue("Bearer "+key,forHTTPHeaderField:"Authorization")
ws=URLSession.shared.webSocketTask(with:request)
ws?.resume()
line(["type":"status","message":"Connecting to OpenAI"])
receive(config)
queue.asyncAfter(deadline:.now()+25){if !ready && !micRunning {end("Connection or microphone setup timed out.")}}
queue.asyncAfter(deadline:.now()+600){end("Ten-minute test session ended.")}
DispatchQueue.global().async {
    while let s=readLine() {
        guard let o=parse(s) else{continue}
        queue.async{
            if o["type"] as? String=="stop" {end("Stopped");return}
            if o["type"] as? String=="result",let id=o["id"] as? String,pending.remove(id) != nil,let result=o["result"],let serialized=try? JSONSerialization.data(withJSONObject:result),let text=String(data:serialized,encoding:.utf8){
                settled.insert(id);send(["type":"conversation.item.create","item":["type":"function_call_output","call_id":id,"output":text]])
                if pending.isEmpty {send(["type":"response.create"])}
            }
            if o["type"] as? String=="test_reply" && ready {
                send(["type":"conversation.item.create","item":["type":"message","role":"user","content":[["type":"input_text","text":"This is a speaker test. Say only: Blender voice is working."]]]])
                send(["type":"response.create"])
            }
            if o["type"] as? String=="interrupt"{
                if responseActive {ignoringReply=true;send(["type":"response.cancel"])};speakerData=Data();speakerGeneration+=1;if let player=speakerProcess,player.isRunning{player.terminate()};speakerStarted=false;queuedFrames=0;speakingUntil=Date.distantPast;line(["type":"status","message":"Listening"])
            }
        }
    }
    queue.async{end("Blender disconnected")}
}
dispatchMain()
