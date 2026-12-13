'use strict';

const Upload = (() => {

    const EXT_META = {
        pdf:  { icon: '📕', cls: 'pdf' },
        docx: { icon: '📘', cls: 'docx' },
        csv:  { icon: '📊', cls: 'csv' },
        txt:  { icon: '📄', cls: 'txt' },
        jpg:  { icon: '🖼', cls: 'img' },
        jpeg: { icon: '🖼', cls: 'img' },
        png:  { icon: '🖼', cls: 'img' },
    };

    const MAX_FILE_SIZE = 20 * 1024 * 1024;

    const POLL_MS = 2000;

    const MAX_POLL_ERRORS = 5;

    const sleep = ms => new Promise(
        resolve => setTimeout(resolve, ms)
    );


    // =====================================================
    // USER IDENTITY - LOCAL TESTING ONLY
    // =====================================================

    const userId = (() => {

        const key = 'rag-demo-user-id';

        const makeId = () =>
            `demo-${globalThis.crypto?.randomUUID?.() ||
            `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;

        try {

            let id = sessionStorage.getItem(key);

            if (!id) {

                id = makeId();

                sessionStorage.setItem(key, id);
            }

            return id;

        } catch (_) {

            return makeId();
        }

    })();


    const headers = {
        'X-User-ID': userId
    };


    const statusEl = document.getElementById(
        'uploadStatus'
    );

    const listEl = document.getElementById(
        'docsList'
    );


    let pendingUploads = 0;

    let tracked = 0;

    let statusTimer;

    // Sequential HTTP uploads,
    // but concurrent backend ingestion
    let uploadTail = Promise.resolve();


    // =====================================================
    // GLOBAL UPLOAD STATUS
    // =====================================================

    function showStatus(type, message) {

        clearTimeout(statusTimer);

        statusEl.style.removeProperty('display');

        statusEl.className = `upload-status ${type}`;

        statusEl.textContent = message;

        if (type !== 'loading') {

            statusTimer = setTimeout(() => {

                statusEl.style.display = 'none';

            }, 5000);
        }
    }


    function refreshSummary() {

        if (pendingUploads || tracked) {

            showStatus(
                'loading',
                `${pendingUploads} awaiting upload · ` +
                `${tracked} tracking ingestion`
            );

        } else {

            showStatus(
                'success',
                'No active uploads or status checks. ' +
                'See document results below.'
            );
        }
    }


    // =====================================================
    // FILE EXTENSION
    // =====================================================

    function getExt(filename) {

        return filename.includes('.')
            ? filename.split('.').pop().toLowerCase()
            : '';
    }


    // =====================================================
    // CREATE DOCUMENT ROW
    // =====================================================

    function createDocumentRow(filename) {

        listEl.querySelector('.docs-empty')?.remove();

        const meta = EXT_META[getExt(filename)] || {
            icon: '📄',
            cls: 'txt'
        };


        const item = document.createElement('div');

        item.className = 'doc-item';


        const icon = document.createElement('div');

        icon.className = `doc-icon ${meta.cls}`;

        icon.textContent = meta.icon;


        const info = document.createElement('div');

        info.className = 'doc-info';


        const name = document.createElement('div');

        name.className = 'doc-name';

        name.title = filename;

        name.textContent = filename;


        const state = document.createElement('div');

        state.className = 'doc-chunks';

        state.setAttribute('aria-live', 'polite');


        info.append(name, state);

        item.append(icon, info);

        listEl.appendChild(item);


        return {
            item,
            info,
            state
        };
    }


    // =====================================================
    // UPDATE DOCUMENT STATUS
    // =====================================================

    function setState(row, state, message) {

        row.item.dataset.status = state;

        row.state.textContent = message;
    }


    // =====================================================
    // HANDLE API RESPONSE
    // =====================================================

    async function readResponse(response) {

        const data = await response.json().catch(
            () => ({})
        );

        if (!response.ok) {

            const detail =
                typeof data.detail === 'string'
                    ? data.detail
                    : `HTTP ${response.status}`;

            const error = new Error(detail);

            error.status = response.status;

            throw error;
        }

        return data;
    }


    // =====================================================
    // RESUME STATUS POLLING
    // =====================================================

    function addResumeButton(row, taskId, apiBase) {

        const button = document.createElement('button');

        button.type = 'button';

        button.className = 'doc-resume';

        button.textContent = 'Resume status check';

        button.addEventListener('click', () => {

            button.remove();

            startTracking(
                row,
                taskId,
                apiBase
            );

        }, { once: true });

        row.info.append(button);
    }


    // =====================================================
    // POLL INGESTION STATUS
    // =====================================================

    async function pollTask(row, taskId, apiBase) {

        let errors = 0;

        while (true) {

            try {

                const response = await fetch(

                    `${apiBase}/ingest/tasks/` +
                    encodeURIComponent(taskId),

                    {
                        headers,
                        cache: 'no-store',
                        signal: AbortSignal.timeout(10000)
                    }

                );

                const data = await readResponse(response);


                switch (data.status) {

                    case 'pending':

                        setState(
                            row,
                            'pending',
                            'Waiting in ingestion queue…'
                        );

                        break;


                    case 'running':

                        setState(
                            row,
                            'running',
                            'Processing document…'
                        );

                        break;


                    case 'completed':

                        if (data.chunks_created === 0) {

                            setState(
                                row,
                                'skipped',
                                'No new chunks (already indexed)'
                            );

                        } else {

                            setState(
                                row,
                                'completed',
                                `${data.chunks_created} chunks indexed`
                            );
                        }

                        return;


                    case 'skipped':

                        setState(
                            row,
                            'skipped',
                            'Already indexed'
                        );

                        return;


                    case 'failed':

                        setState(
                            row,
                            'failed',
                            data.error || 'Ingestion failed'
                        );

                        return;


                    default:

                        throw new Error(
                            'Unexpected task status'
                        );
                }

                errors = 0;

            } catch (error) {

                // Task records are lost on backend restart
                if (error.status === 404) {

                    setState(
                        row,
                        'unknown',
                        'Task not found — server may have restarted'
                    );

                    return;
                }


                if (
                    ++errors >= MAX_POLL_ERRORS ||
                    error.status === 401 ||
                    error.status === 403
                ) {

                    setState(
                        row,
                        'unknown',
                        'Status unavailable — ingestion may still be running'
                    );

                    addResumeButton(
                        row,
                        taskId,
                        apiBase
                    );

                    return;
                }


                setState(
                    row,
                    'unknown',
                    'Connection interrupted — retrying status…'
                );
            }


            // Poll every 2 seconds normally.
            // Increase interval after temporary errors.
            await sleep(
                Math.min(
                    15000,
                    POLL_MS * 2 ** errors
                )
            );
        }
    }


    // =====================================================
    // START BACKGROUND POLLING
    // =====================================================

    function startTracking(row, taskId, apiBase) {

        tracked++;

        refreshSummary();

        void pollTask(
            row,
            taskId,
            apiBase

        ).finally(() => {

            tracked--;

            refreshSummary();
        });
    }


    // =====================================================
    // UPLOAD SINGLE FILE
    // =====================================================

    async function uploadFile(file, row, apiBase) {

        setState(
            row,
            'uploading',
            'Uploading…'
        );


        const formData = new FormData();

        formData.append('file', file);


        try {

            const response = await fetch(

                `${apiBase}/ingest/upload`,

                {
                    method: 'POST',
                    headers,
                    body: formData
                }

            );

            const data = await readResponse(response);


            if (
                response.status !== 202 ||
                !data.task_id
            ) {

                throw new Error(
                    'Unexpected upload response — check backend version'
                );
            }


            row.item.dataset.taskId = data.task_id;

            setState(
                row,
                'pending',
                'Waiting in ingestion queue…'
            );


            // Do not await ingestion completion.
            // Start polling independently.
            startTracking(
                row,
                data.task_id,
                apiBase
            );


        } catch (error) {

            if (error.status) {

                setState(
                    row,
                    'failed',

                    error.status === 429
                        ? 'Queue full — select file again later'
                        : error.message
                );

            } else {

                setState(
                    row,
                    'unknown',
                    'Upload outcome unknown — check API before retrying'
                );
            }

        } finally {

            pendingUploads--;

            refreshSummary();
        }
    }


    // =====================================================
    // FRONTEND UPLOAD QUEUE
    // =====================================================

    function enqueueFile(file, apiBase) {

        const row = createDocumentRow(
            file.name
        );


        if (!Object.hasOwn(
            EXT_META,
            getExt(file.name)
        )) {

            setState(
                row,
                'failed',
                'Unsupported file type'
            );

            return;
        }


        if (
            file.size === 0 ||
            file.size > MAX_FILE_SIZE
        ) {

            setState(

                row,

                'failed',

                file.size === 0
                    ? 'Empty file'
                    : 'File exceeds 20 MB'
            );

            return;
        }


        setState(
            row,
            'pending',
            'Waiting to upload…'
        );


        pendingUploads++;

        refreshSummary();


        // Next HTTP upload starts when previous upload
        // receives a response, not when ingestion finishes.
        uploadTail = uploadTail.then(

            () => uploadFile(
                file,
                row,
                apiBase
            )
        );
    }


    // =====================================================
    // INITIALIZE UPLOAD MODULE
    // =====================================================

    function init(apiBase) {

        const dropZone = document.getElementById(
            'dropZone'
        );

        const fileInput = document.getElementById(
            'fileInput'
        );


        // File picker
        fileInput.addEventListener('change', () => {

            Array.from(fileInput.files).forEach(

                file => enqueueFile(file, apiBase)
            );

            fileInput.value = '';
        });


        // Drag-over
        dropZone.addEventListener('dragover', event => {

            event.preventDefault();

            dropZone.classList.add('drag-over');
        });


        // Drag-leave
        dropZone.addEventListener('dragleave', () => {

            dropZone.classList.remove('drag-over');
        });


        // File drop
        dropZone.addEventListener('drop', event => {

            event.preventDefault();

            dropZone.classList.remove('drag-over');

            Array.from(event.dataTransfer.files).forEach(

                file => enqueueFile(file, apiBase)
            );
        });
    }


    return { init };

})();