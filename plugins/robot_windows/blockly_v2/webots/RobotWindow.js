// Vendored from Webots R2025a commit c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b.
// Source: resources/web/wwi/RobotWindow.js (Apache-2.0).
// Local hardening: malformed robot payloads are logged and ignored instead of throwing.
import {getGETQueryValue} from './request_methods.js';

export default class RobotWindow {
  constructor(options) {
    this.preserveDocument = !!(options && options.preserveDocument);
    this.transportClosed = false;
    this.documentSession = options && options.documentSession;
    this.transportFailureCode = null;
    this.closeListeners = [];
    this.name = decodeURI(getGETQueryValue('name', 'undefined'));
    if (window.location.href.includes('/~WEBOTS_HOME/'))
      this.wsServer = window.location.href.substring(0, window.location.href.indexOf('/~WEBOTS_HOME/') + 1);
    else
      this.wsServer = window.location.href.substring(0, window.location.href.indexOf('/robot_windows/') + 1);
    this.wsServer = this.wsServer.replace('https://', 'wss://').replace('http://', 'ws://');
    this.socket = new WebSocket(this.wsServer);
    this.pendingMsgs = [];
    this.connect();
  };

  send(message) {
    if (this.preserveDocument && (this.transportClosed || this.socket.readyState >= 2))
      throw Object.assign(new Error('Robot Window transport closed'), {code:'TRANSPORT_CLOSED'});
    if (this.socket.readyState !== 1)
      this.pendingMsgs.push(message);
    else {
      const wire = this.documentSession ? this.documentSession.encode(message) : message;
      if (wire !== null) this.socket.send('robot:' + this.name + ':' + wire);
    }
  }

  addCloseListener(listener) {
    if (!this.preserveDocument) return;
    if (this.transportClosed) listener();
    else this.closeListeners.push(listener);
  }

  receive(message, robot) { // to be overridden
    console.log("Robot window received message from Robot '" + robot + "': " + message);
  }

  setTitle(title) {
    document.title = title;
  }

  connect() {
    this.socket.onopen = (event) => { this.#onSocketOpen(event); };
    this.socket.onmessage = (event) => { this.#onSocketMessage(event); };
    this.socket.onclose = (event) => { this.#onSocketClose(event); };
    this.socket.onerror = (event) => { };
    this.send('init robot window');
  }

  #onSocketOpen(event) {
    if (this.transportClosed) { this.socket.close(); return; }
    while (this.pendingMsgs.length > 0)
      this.send(this.pendingMsgs.shift());
  }

  #onSocketMessage(event) {
    const socketData = event.data.split(/\r?\n/);
    for (let i = 0, len = socketData.length; i < len; i++) {
      if (this.transportClosed) return; // A restart can retire us mid-batch.
      const data = socketData[i];
      const ignoreData = ['application/json:', 'stdout:', 'stderr:'].some(sw => data.startsWith(sw));
      if (data.startsWith('robot:')) {
        const messageMatch = data.match('"message":"(.*)","name"');
        const robotMatch = data.match(',"name":"(.*)"}');
        if (!messageMatch || !robotMatch) {
          console.log('WebSocket error: Malformed robot message ignored: "' + data + '"');
          continue;
        }
        let message = messageMatch[1];
        const robot = robotMatch[1];
        message = message.replace(/\\/g, '');
        if (this.name === robot) { // receive only the messages of our robot.
          if (this.documentSession) {
            try { message = this.documentSession.decode(message, wire => this.socket.send('robot:' + this.name + ':' + wire)); }
            catch (error) { this.endSession(error.code); return; }
          }
          if (message !== null) this.receive(message, robot);
        }
      } else if (!ignoreData)
        console.log('WebSocket error: Unknown message received: "' + data + '"');
    }
  }

  endSession(code) {
    if (!this.preserveDocument || this.transportClosed) return;
    this.transportClosed = true;
    this.transportFailureCode = code || 'TRANSPORT_CLOSED';
    if (this.documentSession) this.documentSession.close();
    this.pendingMsgs.length = 0;
    for (const listener of this.closeListeners.splice(0)) {
      try { listener(); } catch (error) { console.error(error); }
    }
    if (this.socket.readyState === 1) this.socket.close();
  }

  #onSocketClose(event) {
    if (this.preserveDocument) return this.endSession();
    // https://tools.ietf.org/html/rfc6455#section-7.4.1
    if ((event.code > 1001 && event.code < 1016) || (event.code === 1001)) {
      if (this.socket)
        this.socket.close();
      window.close();
    }
  }
};
