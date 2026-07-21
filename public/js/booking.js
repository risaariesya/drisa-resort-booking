(function () {
  const checkin = document.getElementById("checkin");
  const checkout = document.getElementById("checkout");
  const roomSelect = document.getElementById("room-select");
  const adults = document.getElementById("adults");
  const message = document.getElementById("availability-message");
  const preview = document.getElementById("price-preview");
  const total = document.getElementById("estimated-total");
  const detail = document.getElementById("estimate-detail");
  if (!checkin || !checkout || !roomSelect) return;

  const originalOptions = Array.from(roomSelect.options).slice(1).map((option) => ({
    value: option.value,
    text: option.textContent,
    rate: option.dataset.rate,
    maxAdults: option.dataset.maxAdults,
  }));

  function numberOfNights() {
    if (!checkin.value || !checkout.value) return 0;
    const start = new Date(checkin.value + "T00:00:00");
    const end = new Date(checkout.value + "T00:00:00");
    return Math.round((end - start) / 86400000);
  }

  function updatePrice() {
    const option = roomSelect.selectedOptions[0];
    const nights = numberOfNights();
    if (!option || !option.dataset.rate || nights <= 0) {
      preview.hidden = true;
      return;
    }
    const rateCents = Number(option.dataset.rate);
    total.textContent = new Intl.NumberFormat("ms-MY", {
      style: "currency",
      currency: "MYR",
    }).format((rateCents * nights) / 100);
    detail.textContent = nights + " malam × RM " + (rateCents / 100).toFixed(2);
    preview.hidden = false;
    const max = Number(option.dataset.maxAdults || 6);
    Array.from(adults.options).forEach((item) => {
      item.disabled = Number(item.value) > max;
    });
    if (Number(adults.value) > max) adults.value = String(max);
  }

  async function refreshAvailability() {
    if (!checkin.value || !checkout.value || numberOfNights() <= 0) {
      updatePrice();
      return;
    }
    message.textContent = "Sedang menyemak ketersediaan…";
    const selected = roomSelect.value;
    try {
      const params = new URLSearchParams({
        checkin: checkin.value,
        checkout: checkout.value,
      });
      const response = await fetch("/api/availability?" + params.toString());
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Semakan gagal.");
      const availableIds = new Set(payload.rooms.map((room) => String(room.id)));
      roomSelect.innerHTML = '<option value="">Pilih bilik</option>';
      originalOptions.forEach((room) => {
        if (!availableIds.has(room.value)) return;
        const option = document.createElement("option");
        option.value = room.value;
        option.textContent = room.text;
        option.dataset.rate = room.rate;
        option.dataset.maxAdults = room.maxAdults;
        option.selected = room.value === selected;
        roomSelect.appendChild(option);
      });
      message.textContent = payload.rooms.length
        ? payload.rooms.length + " bilik tersedia untuk tarikh ini."
        : "Tiada bilik tersedia. Sila pilih tarikh lain.";
      updatePrice();
    } catch (error) {
      message.textContent = error.message;
    }
  }

  checkin.addEventListener("change", function () {
    checkout.min = checkin.value;
    if (checkout.value && checkout.value <= checkin.value) checkout.value = "";
    refreshAvailability();
  });
  checkout.addEventListener("change", refreshAvailability);
  roomSelect.addEventListener("change", updatePrice);
  updatePrice();
})();

