module.exports = function (api) {
  api.cache(true);
  return {
    presets: ['babel-preset-expo'],
    plugins: [
      // Prevent app and shared-package diagnostics (including transport errors)
      // from writing parameters to logcat. Keep thrown errors and UI feedback.
      function privacyLogs({ types: t }) {
        return {
          visitor: {
            CallExpression(path, state) {
              if (!/[/\\](apps[/\\]mobile|packages[/\\]shared)[/\\]/.test(state.filename || ''))
                return;
              const callee = path.node.callee;
              if (
                t.isMemberExpression(callee) &&
                t.isIdentifier(callee.object, { name: 'console' })
              ) {
                path.node.arguments = [t.stringLiteral('Wallet diagnostic (redacted)')];
              }
            },
          },
        };
      },
      'react-native-reanimated/plugin',
    ],
  };
};
