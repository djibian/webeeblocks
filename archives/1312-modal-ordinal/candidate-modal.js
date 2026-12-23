  function chooseActivityOrdinal(catalogue) {
    return new Promise(function(resolve, reject) {
      if (typeof HTMLDialogElement === 'undefined') {
        reject(new Error('sélecteur d’activité indisponible dans ce navigateur'));
        return;
      }

      if (!catalogue || !Array.isArray(catalogue.names) || !Array.isArray(catalogue.counts) ||
          Object.keys(catalogue).sort().join(',') !== 'counts,names' ||
          catalogue.names.length !== 8 || catalogue.counts.length !== 8 ||
          catalogue.names.some(function(name) { return typeof name !== 'string' || !name.trim(); }) ||
          new Set(catalogue.names).size !== 8 ||
          catalogue.counts.some(function(count) { return !Number.isInteger(count) || count < 1; }) ||
          catalogue.counts.reduce(function(sum,count) { return sum + count; }, 0) !== 35) {
        reject(new Error('catalogue des activités indisponible'));
        return;
      }
      var names = catalogue.names.slice();
      var counts = catalogue.counts.slice();

      var dialog = document.createElement('dialog');
      dialog.id = 'activityChooser';
      dialog.setAttribute('aria-labelledby', 'activityChooserTitle');
      dialog.style.maxWidth = 'min(560px, calc(100vw - 32px))';
      dialog.style.border = '1px solid #c8d2dd';
      dialog.style.borderRadius = '12px';
      dialog.style.padding = '18px';

      var title = document.createElement('h2');
      title.id = 'activityChooserTitle';
      title.textContent = 'Démarrer une activité';
      title.style.margin = '0 0 8px';
      title.style.fontSize = '19px';
      dialog.appendChild(title);

      var introduction = document.createElement('p');
      introduction.textContent = 'Choisis l’activité et son parcours.';
      introduction.style.marginBottom = '14px';
      dialog.appendChild(introduction);

      function select(labelText, id) {
        var label = document.createElement('label');
        label.htmlFor = id;
        label.textContent = labelText;
        label.style.display = 'block';
        label.style.marginTop = '7px';
        var field = document.createElement('select');
        field.id = id;
        field.style.width = '100%';
        dialog.appendChild(label);
        dialog.appendChild(field);
        return field;
      }
      function addOption(field, label, value) {
        var option = document.createElement('option');
        option.textContent = label;
        option.value = value;
        field.appendChild(option);
      }
      function ordinal(value, max) {
        return /^[1-9][0-9]*$/.test(value) && Number(value) <= max ? Number(value) : 0;
      }
      var activity = select('Activité', 'activityChooserActivity');
      var variant = select('Parcours', 'activityChooserVariant');
      addOption(activity, 'Choisir une activité', '');
      names.forEach(function(name, index) {
        addOption(activity, 'A' + (index + 1) + ' — ' + name, String(index + 1));
      });

      var accept = document.createElement('button');
      accept.type = 'button';
      accept.textContent = 'Choisir';
      accept.style.marginTop = '14px';
      accept.style.marginRight = '7px';
      dialog.appendChild(accept);
      function choice() {
        var a = ordinal(activity.value, names.length);
        var v = a ? ordinal(variant.value, counts[a - 1]) : 0;
        return v && !variant.disabled ? {activity: a, variant: v} : null;
      }
      function updateAccept() { accept.disabled = !choice(); }
      function resetVariant() {
        variant.replaceChildren();
        addOption(variant, 'Choisir un parcours', '');
        var a = ordinal(activity.value, names.length);
        variant.disabled = !a;
        if (a) {
          for (var v = 1; v <= counts[a - 1]; ++v)
            addOption(variant, 'Parcours ' + v, String(v));
        }
        variant.value = '';
        updateAccept();
      }
      activity.addEventListener('change', resetVariant);
      variant.addEventListener('change', updateAccept);
      accept.addEventListener('click', function() {
        var pair = choice();
        if (pair) finish(pair);
      });
      resetVariant();

      var cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.textContent = 'Annuler';
      cancel.style.marginTop = '14px';
      cancel.addEventListener('click', function() { finish(null); });
      dialog.appendChild(cancel);

      var settled = false;
      function finish(pair) {
        if (settled) return;
        settled = true;
        if (dialog.open) dialog.close();
        dialog.remove();
        resolve(pair);
      }
      dialog.addEventListener('cancel', function(event) {
        event.preventDefault();
        finish(null);
      });

      dialog.addEventListener('close', function() { finish(null); });
      document.body.appendChild(dialog);
      dialog.showModal();
      activity.focus();
    });
  }

