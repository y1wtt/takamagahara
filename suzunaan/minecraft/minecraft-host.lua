local function read_varint(data, cursor)
    local value = 0
    for byte_index = 0, 4 do
        local byte = data:byte(cursor + byte_index)
        if not byte then
            return nil
        end
        value = value | ((byte & 0x7f) << (7 * byte_index))
        if byte < 0x80 then
            return value, cursor + byte_index + 1
        end
    end
    return nil
end

core.register_fetches("minecraft_host", function(txn)
    local data = txn.req:dup()
    if not data then
        return nil
    end
    local length, cursor = read_varint(data, 1)
    if not length or length > 1024 or #data < cursor + length - 1 then
        return nil
    end
    local packet_end = cursor + length - 1
    data = data:sub(1, packet_end)

    local packet_id, protocol_start = read_varint(data, cursor)
    if packet_id ~= 0 then
        return nil
    end
    local _, host_start = read_varint(data, protocol_start)
    if not host_start then
        return nil
    end
    local host_length, host_cursor = read_varint(data, host_start)
    if not host_length or host_length < 1 or host_length > 255 then
        return nil
    end
    local host_end = host_cursor + host_length - 1
    if host_end + 3 ~= packet_end then
        return nil
    end
    local intent = data:byte(packet_end)
    if intent ~= 1 and intent ~= 2 and intent ~= 3 then
        return nil
    end
    return data:sub(host_cursor, host_end)
end)
