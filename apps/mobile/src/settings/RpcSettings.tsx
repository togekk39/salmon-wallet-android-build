import {
  endpoints,
  initialPolicy,
  publicNodes,
  type Policy,
  type RpcChain,
  type RpcNode,
} from '@salmon/shared';
import { useState, useSyncExternalStore } from 'react';
import {
  Modal,
  View,
  Text,
  Pressable,
  Switch,
  ScrollView,
  TextInput,
  StyleSheet,
  ActivityIndicator,
} from 'react-native';
import { useTranslation } from 'react-i18next';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useSemantic } from '../theme/useThemedStyles';

const chains = Object.keys(publicNodes) as RpcChain[];
const host = (url: string) => new URL(url).host;
export function RpcSettings() {
  const { t } = useTranslation();
  const colors = useSemantic();
  const tr = (key: string) => t('direct.' + key);
  const [open, setOpen] = useState(false);
  const [network, setNetwork] = useState<RpcChain>('solana-mainnet');
  const [editing, edit] = useState<number | null>(null);
  const [url, setUrl] = useState('');
  const [pin, setPin] = useState('');
  const [ws, setWs] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  useSyncExternalStore(endpoints.subscribe, endpoints.version);
  const policy = endpoints.current ?? { ...initialPolicy(), customOnly: true };
  const custom = policy.nodes[network] ?? [];
  const servers = custom.length || policy.customOnly ? custom : publicNodes[network];
  const text = { color: colors.text.primary };
  const accent = { color: colors.accent.ink };
  const box = { backgroundColor: colors.surface.raised, borderColor: colors.border.raised };
  const clear = () => {
    edit(null);
    setUrl('');
    setWs('');
    setPin('');
    setNotice('');
  };
  const close = () => {
    if (!busy) {
      clear();
      setOpen(false);
    }
  };
  async function commit(changes: Partial<Policy>) {
    if (busy) return;
    setBusy(true);
    try {
      await endpoints.save({ ...policy, ...changes });
      clear();
      setNotice(tr('saved'));
    } catch {
      setNotice(tr('invalid'));
    } finally {
      setBusy(false);
    }
  }
  function update(nodes: RpcNode[]) {
    return commit({ nodes: { ...policy.nodes, [network]: nodes } });
  }
  async function probe(node: RpcNode) {
    setBusy(true);
    try {
      const ms = await endpoints.probe(network, node);
      setNotice(tr('healthy') + ' · ' + ms + ' ms');
    } catch {
      setNotice(tr('probeFailed'));
    } finally {
      setBusy(false);
    }
  }
  function button(label: string, action: () => void, selected = false, id?: string) {
    return (
      <Pressable
        key={id ?? label}
        testID={id}
        accessibilityRole="button"
        disabled={busy}
        onPress={action}
        style={[styles.button, box, selected && { borderColor: colors.accent.ink }]}
      >
        <Text style={[styles.label, selected ? accent : text]}>{label}</Text>
      </Pressable>
    );
  }
  function toggle(field: 'customOnly' | 'images' | 'merchants' | 'failover' | 'swaps') {
    const restricted =
      policy.customOnly && (field === 'images' || field === 'merchants' || field === 'swaps');
    return (
      <View style={styles.toggle}>
        <Text style={[styles.flex, text]}>{tr(field)}</Text>
        <Switch
          accessibilityLabel={tr(field)}
          value={!restricted && policy[field] === true}
          disabled={busy || restricted}
          onValueChange={(value) => commit({ [field]: value })}
        />
      </View>
    );
  }
  return (
    <View style={styles.section}>
      <Text style={[styles.heading, text]}>{tr('network')}</Text>
      {button(tr('title'), () => setOpen(true), true, 'rpc-endpoints')}
      <Modal visible={open} onRequestClose={close} animationType="slide">
        <SafeAreaView style={[styles.flex, { backgroundColor: colors.surface.bedrock }]}>
          <View style={styles.header}>
            <Text style={[styles.heading, styles.flex, text]}>{tr('title')}</Text>
            {button(tr('done'), close, false, 'rpc-done')}
          </View>
          {busy ? (
            <ActivityIndicator />
          ) : (
            !!notice && (
              <Text accessibilityLiveRegion="polite" style={[styles.notice, text]}>
                {notice}
              </Text>
            )
          )}
          <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
            {!endpoints.current && <Text style={text}>{tr('locked')}</Text>}
            <Text style={text}>{tr('explain')}</Text>
            {toggle('customOnly')}
            {toggle('failover')}
            <View style={styles.wrap}>
              {chains.map((id) =>
                button(
                  id,
                  () => {
                    clear();
                    setNetwork(id);
                  },
                  network === id,
                  'rpc-chain-' + id
                )
              )}
            </View>
            <Text style={[styles.heading, text]}>
              {network.startsWith('bitcoin') ? 'Bitcoin · Esplora' : 'Solana · JSON-RPC'}
            </Text>
            {!servers.length && <Text style={text}>{tr('none')}</Text>}
            {servers.map((node, i) => {
              const health = endpoints.status(network, node);
              return (
                <View key={i} style={[styles.box, box]}>
                  <Text style={[styles.label, accent]}>
                    {i === 0 ? tr('primary') : tr('fallback') + ' ' + i} · {host(node.http)}
                  </Text>
                  <Text style={text}>
                    {custom.length ? tr('custom') : tr('public')} ·{' '}
                    {i > 0 && !policy.failover
                      ? tr('off')
                      : health
                        ? tr(health.state) + ' · ' + health.ms + ' ms'
                        : tr('untested')}
                  </Text>
                  <View style={styles.wrap}>
                    {(i === 0 || policy.failover) &&
                      button(tr('test'), () => probe(node), false, 'rpc-test-' + i)}
                    {!!custom.length &&
                      i > 0 &&
                      button(tr('promote'), () =>
                        update([node, ...custom.filter((_, j) => i !== j)])
                      )}
                    {!!custom.length &&
                      button(tr('edit'), () => {
                        edit(i);
                        setUrl(node.http);
                        setWs(node.ws ?? '');
                        setPin(node.genesisHash ?? '');
                        setNotice('');
                      })}
                    {!!custom.length &&
                      button(tr('delete'), () => update(custom.filter((_, j) => i !== j)))}
                  </View>
                </View>
              );
            })}
            <Text style={text}>{tr('rules')}</Text>
            {network === 'solana-localnet' && (
              <>
                <Text style={text}>{tr('localHint')}</Text>
                <TextInput
                  testID="rpc-genesis"
                  value={pin}
                  onChangeText={setPin}
                  accessibilityLabel="Genesis hash"
                  placeholder="Genesis hash"
                  placeholderTextColor={colors.text.secondary}
                  style={[styles.input, text, box]}
                  autoCapitalize="none"
                  autoCorrect={false}
                  autoComplete="off"
                  editable={!busy}
                />
              </>
            )}
            <TextInput
              testID="rpc-http"
              value={url}
              onChangeText={setUrl}
              accessibilityLabel="HTTPS"
              placeholder="https://"
              placeholderTextColor={colors.text.secondary}
              style={[styles.input, text, box]}
              secureTextEntry
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="off"
              editable={!busy}
            />
            {network.startsWith('solana') && (
              <TextInput
                testID="rpc-ws"
                value={ws}
                onChangeText={setWs}
                accessibilityLabel="WSS"
                placeholder="wss://"
                placeholderTextColor={colors.text.secondary}
                style={[styles.input, text, box]}
                secureTextEntry
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete="off"
                editable={!busy}
              />
            )}
            <View style={styles.wrap}>
              {button(
                editing === null ? tr('add') : tr('save'),
                () => {
                  const next = [...custom];
                  next[editing ?? next.length] = {
                    http: url.trim(),
                    ws: ws.trim() || undefined,
                    ...(network === 'solana-localnet' ? { genesisHash: pin.trim() } : {}),
                  };
                  void update(next);
                },
                true,
                'rpc-save'
              )}
              {button(tr('cancel'), clear)}
            </View>
            <Text style={[styles.heading, text]}>{tr('privacy')}</Text>
            {button(tr('optionalOff'), () =>
              commit({ images: false, merchants: false, prices: 'off', swaps: false })
            )}
            {toggle('images')}
            {toggle('merchants')}
            {toggle('swaps')}
            <Text style={text}>{tr('prices')}</Text>
            <View style={styles.wrap}>
              {(['off', 'jupiter', 'coingecko'] as const)
                .filter((p) => !policy.customOnly || p === 'off')
                .map((p) =>
                  button(
                    p === 'off' ? tr('off') : p === 'jupiter' ? 'Jupiter' : 'CoinGecko',
                    () => commit({ prices: p }),
                    policy.customOnly ? p === 'off' : policy.prices === p
                  )
                )}
            </View>
            <Text style={[styles.heading, text]}>{tr('services')}</Text>
            {chains.map((id) => (
              <Text key={id} style={text}>
                {id} ·{' '}
                {endpoints
                  .list(id)
                  .map((n) => host(n.http))
                  .join(', ') || tr('none')}
              </Text>
            ))}
            <Text style={text}>{tr('external')}</Text>
          </ScrollView>
        </SafeAreaView>
      </Modal>
    </View>
  );
}
const styles = StyleSheet.create({
  flex: { flex: 1 },
  section: { gap: 10, paddingVertical: 16 },
  heading: { fontSize: 18, fontWeight: '600' },
  header: {
    paddingHorizontal: 18,
    paddingVertical: 10,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  content: { padding: 18, gap: 14, paddingBottom: 72 },
  label: { fontSize: 15, fontWeight: '600' },
  toggle: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  wrap: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  notice: { paddingHorizontal: 18, paddingVertical: 8 },
  box: { padding: 14, gap: 10, borderWidth: 1, borderRadius: 14 },
  button: {
    borderWidth: 1,
    borderRadius: 12,
    paddingHorizontal: 14,
    minHeight: 46,
    justifyContent: 'center',
  },
  input: { padding: 14, fontSize: 16, borderWidth: 1, borderRadius: 12 },
});
