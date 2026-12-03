"""Voice command helpers with typed fallback and optional speech packages."""
from agents import AuditorAgent, BidderAgent
_WHISPER_MODELS={}

def route_command(text,role='auditor',auditor=None,bidder=None,model=None):
    text=(text or '').strip()
    if not text:return {'action':'help','answer':'Type or speak a command to get started.'}
    if role=='bidder':return (bidder or BidderAgent([])).handle(text,model=model)
    return (auditor or AuditorAgent([],[])).handle(text,model=model)

def transcribe_audio(audio_bytes,model='base'):
    try: from faster_whisper import WhisperModel
    except ImportError as e: raise RuntimeError('Install faster-whisper to enable voice transcription') from e
    import tempfile,os
    with tempfile.NamedTemporaryFile(suffix='.wav',delete=False) as f:
        f.write(audio_bytes); path=f.name
    try:
        engine=_WHISPER_MODELS.get(model)
        if engine is None:
            engine=WhisperModel(model,device='cpu',compute_type='int8'); _WHISPER_MODELS[model]=engine
        segments,_=engine.transcribe(path)
        return ' '.join(s.text.strip() for s in segments)
    except Exception as e: raise RuntimeError(f'Audio transcription failed: {e}') from e
    finally: os.unlink(path)

def speak(text,output_path):
    try: import edge_tts
    except ImportError as e: raise RuntimeError('Install edge-tts to enable spoken responses') from e
    import asyncio
    async def save(): await edge_tts.Communicate(text,voice='en-IN-NeerjaNeural').save(str(output_path))
    try: asyncio.run(save()); return str(output_path)
    except Exception as e: raise RuntimeError(f'Speech generation failed: {e}') from e

def tag_feedback(text):
    s=(text or '').lower()
    tags={
        'work_not_done':('not done','incomplete','missing work','unfinished','काम अधूरा','काम नहीं हुआ','வேலை முடியவில்லை','పని పూర్తి కాలేదు','ಕೆಲಸ ಆಗಿಲ್ಲ','কাজ অসম্পূর্ণ'),
        'quality':('poor quality','crack','damaged','substandard','खराब गुणवत्ता','टूटा हुआ','தரம் குறைவு','నాణ్యత లేదు','ಕಳಪೆ ಗುಣಮಟ್ಟ','খারাপ মান'),
        'overbilling':('overcharged','overbilling','excess payment','ज्यादा भुगतान','अधिक भुगतान','அதிக கட்டணம்','అధిక చెల్లింపు','ಹೆಚ್ಚುವರಿ ಪಾವತಿ','অতিরিক্ত বিল'),
        'delay':('delay','late','months overdue','देरी','देर से','தாமதம்','ఆలస్యం','ವಿಳಂಬ','দেরি'),
    }
    issue=next((k for k,terms in tags.items() if any(term in s for term in terms)),'general_observation')
    scripts={'hi':('\u0900','\u097f'),'bn':('\u0980','\u09ff'),'ta':('\u0b80','\u0bff'),'te':('\u0c00','\u0c7f'),'kn':('\u0c80','\u0cff')}
    language=next((code for code,(lo,hi) in scripts.items() if any(lo<=c<=hi for c in s)),'en')
    return {'issue_tag':issue,'language':language}
