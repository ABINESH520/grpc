// Main animations and interactivty script

document.addEventListener("DOMContentLoaded", () => {
    // 1. Setup Binary Rain Matrix Background
    const canvas = document.getElementById('matrixCanvas');
    if (canvas) {
        const ctx = canvas.getContext('2d');

        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;

        const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$+-*/=%""\'#&_(),.;:?!\\|{}<>[]^~';
        const fontSize = 16;
        const columns = canvas.width / fontSize;

        const drops = [];
        for (let x = 0; x < columns; x++) {
            drops[x] = 1;
        }

        function draw() {
            ctx.fillStyle = 'rgba(11, 16, 26, 0.05)'; // Darker matching background
            ctx.fillRect(0, 0, canvas.width, canvas.height);

            ctx.fillStyle = '#00ff6a'; // Neon green text
            ctx.shadowBlur = 5;
            ctx.shadowColor = '#00ff6a';
            ctx.font = fontSize + 'px monospace';

            for (let i = 0; i < drops.length; i++) {
                const text = letters.charAt(Math.floor(Math.random() * letters.length));
                ctx.fillText(text, i * fontSize, drops[i] * fontSize);

                if (drops[i] * fontSize > canvas.height && Math.random() > 0.975) {
                    drops[i] = 0;
                }
                drops[i]++;
            }
            ctx.shadowBlur = 0; // Reset for next frame rect fill
        }

        // Handle resize
        window.addEventListener('resize', () => {
            canvas.width = window.innerWidth;
            canvas.height = window.innerHeight;
        });

        setInterval(draw, 33);
    }

    // 2. Drag and Drop for Uploads
    const uploadArea = document.getElementById('uploadArea');
    const fileInput = document.getElementById('fileInput');
    const fileNameDisplay = document.getElementById('fileNameDisplay');

    if (uploadArea && fileInput) {
        uploadArea.addEventListener('click', () => {
            fileInput.click();
        });

        uploadArea.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadArea.classList.add('dragover');
        });

        uploadArea.addEventListener('dragleave', () => {
            uploadArea.classList.remove('dragover');
        });

        uploadArea.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadArea.classList.remove('dragover');
            if (e.dataTransfer.files.length > 0) {
                fileInput.files = e.dataTransfer.files;
                updateFileNameDisplay();
            }
        });

        fileInput.addEventListener('change', updateFileNameDisplay);

        function updateFileNameDisplay() {
            if (fileInput.files.length > 0) {
                fileNameDisplay.innerHTML = `<i class="bi bi-file-earmark-check border-0 fs-1 text-success"></i><br>Selected: <strong>${fileInput.files[0].name}</strong>`;
            } else {
                fileNameDisplay.innerHTML = `<i class="bi bi-cloud-arrow-up fs-1"></i><br>Click or drag file here to upload`;
            }
        }
    }
});

// Copy to clipboard utility
function copyToClipboard(elementId) {
    const textToCopy = document.getElementById(elementId).innerText;
    navigator.clipboard.writeText(textToCopy).then(() => {
        alert("Hash copied to clipboard!");
    }).catch(err => {
        console.error('Failed to copy: ', err);
    });
}
