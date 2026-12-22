import { useEffect, useState, useSyncExternalStore, type ComponentProps } from 'react';
import { Image as ExpoImage } from 'expo-image';
import { Image as NativeImage } from 'react-native';
import { fetch as expoFetch } from 'expo/fetch';
import { endpoints, remoteImage, PRESET_AVATAR_URLS } from '@salmon/shared';

// Never give the native image loader an external URL, headers or an
// alternate source. It could follow a redirect without consulting policy.
function useImageSource(source: unknown) {
  const version = useSyncExternalStore(endpoints.subscribe, endpoints.version);
  const [image, setImage] = useState<{ version: number; uri: string; data: string }>();
  const raw = typeof source === 'string' ? source : (source as { uri?: unknown } | undefined)?.uri;
  const uri = typeof raw === 'string' ? raw : '';
  const remote = endpoints.optional?.images && /^https:\/\//i.test(uri);
  useEffect(() => {
    if (!remote) return;
    const stop = new AbortController();
    void remoteImage(uri, stop.signal, expoFetch as unknown as typeof fetch)
      .then((data) => {
        if (!stop.signal.aborted && version === endpoints.version())
          setImage({ uri, version, data });
      })
      .catch(() => {
        if (!stop.signal.aborted) setImage(undefined);
      });
    return () => stop.abort();
  }, [remote, uri, version]);
  if (typeof source === 'number') return source;
  if (
    PRESET_AVATAR_URLS.includes(uri) ||
    /^data:image\/(?:png|jpeg|webp|gif);base64,/.test(uri) ||
    uri.startsWith('file:///')
  )
    return { uri };
  if (remote && image?.uri === uri && image.version === version) return { uri: image.data };
  return null;
}
export function Image(props: ComponentProps<typeof ExpoImage>) {
  const source = useImageSource(props.source);
  return source !== null ? (
    <ExpoImage {...props} source={source} placeholder={undefined} cachePolicy="none" />
  ) : null;
}
export function PrivateNativeImage(props: ComponentProps<typeof NativeImage>) {
  const source = useImageSource(props.source);
  return source !== null ? (
    <NativeImage
      {...props}
      source={source}
      src={undefined}
      srcSet={undefined}
      defaultSource={undefined}
      loadingIndicatorSource={undefined}
    />
  ) : null;
}
