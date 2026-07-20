const WebSocket = require('ws');
const ws = new WebSocket('ws://localhost:3000');

ws.on('open', () => {
    console.log("Connected to server, setting slot range to 5-14...");
    ws.send(JSON.stringify({
        type: 'setSlotRange',
        startSlot: 5,
        endSlot: 14
    }));
    setTimeout(() => {
        ws.close();
        process.exit(0);
    }, 500);
});
