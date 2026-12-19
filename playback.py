"""Local metadata and playback state shared by the editor and touch screen."""
import re


def track(media):
    title = str(media.get('title') or '').strip()
    artist = str(media.get('artist') or '').strip()
    if media.get('status') == 'Window' or media.get('fallback') == 'window':
        parts = re.split(r'\s+[-–—|]\s+', title, maxsplit=1)
        if len(parts) == 2:
            title = parts[0]
            artist = artist or parts[1]
    return title, artist


class WindowPlayback:
    """Filter a silent sample during music and allow a short fade after pausing."""
    def __init__(self):
        self.source=self.title=None
        self.playing=None
        self.hold_until=0
        self.silent_at=None

    def accept_toggle(self,now):
        self.playing=not self.playing
        self.hold_until=now+1.3
        self.silent_at=None
        return self.playing

    def observe(self,media,now):
        if media.get('status')!='Window':
            self.__init__()
            return media
        key=media.get('source'),media.get('title')
        if key!=(self.source,self.title):
            self.__init__()
            self.source,self.title=key
        if now>=self.hold_until:
            sample=media.get('playing')
            if sample is not None:
                if self.playing and not sample and media.get('audio')==1:
                    if self.silent_at is None:
                        self.silent_at=now
                    if now-self.silent_at>=.75:
                        self.playing=False
                else:
                    self.playing=sample
                    self.silent_at=None
        return dict(media,playing=self.playing) if self.playing is not None else media
