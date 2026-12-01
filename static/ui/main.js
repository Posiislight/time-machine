import { route, start } from './router.js';
import { init } from './shell.js';
import { gallery } from './screens/gallery.js';
import { sessionsScreen } from './screens/sessions.js';
import { demoScreen } from './screens/demo.js';
import { workspaceScreen } from './screens/workspace.js';
import { rollbackScreen } from './screens/rollback.js';
import { selectiveScreen } from './screens/selective.js';
import { recoveryScreen } from './screens/recovery.js';

init(document.getElementById('top'));
route('/sessions', sessionsScreen);
route('/demo', demoScreen);
route('/s/:id', workspaceScreen);
route('/s/:id/rollback', rollbackScreen);
route('/s/:id/selective', selectiveScreen);
route('/s/:id/recovery', recoveryScreen);
route('/_components', () => gallery());
start(document.getElementById('view'), '/sessions');
